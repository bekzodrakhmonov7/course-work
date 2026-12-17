"""The network log of the model-policy suite (Table 12, row SR-08, FR-17, FR-18; the author's answers of 25 November
2026): a capture by tcpdump of one container's network namespace, read for what it sent out. Counted are its DNS
queries (and the addresses their answers gave), the TCP connections it began (a SYN without ACK) to addresses outside
the Compose networks, and the server name (SNI) of every TLS ClientHello; together they give its connections to a
provider's host. Only IPv4 and IPv6 over Ethernet or Linux's cooked capture (`tcpdump -i any`) are read."""

from __future__ import annotations

import ipaddress
import struct
from collections.abc import Iterator

ETHERNET, LINUX_SLL, LINUX_SLL2 = 1, 113, 276
IPV4, IPV6 = 0x0800, 0x86DD
TCP, UDP = 6, 17
SYN, ACK = 0x02, 0x10


def read_capture(data: bytes) -> list[tuple[int, bytes]]:
    """The frames of a pcap file, each with the file's link type."""
    magic = data[:4]
    if magic in (b"\xd4\xc3\xb2\xa1", b"\x4d\x3c\xb2\xa1"):
        order = "<"
    elif magic in (b"\xa1\xb2\xc3\xd4", b"\xa1\xb2\x3c\x4d"):
        order = ">"
    else:
        raise ValueError("not a pcap file (pcapng is not read: tcpdump -w writes pcap)")
    linktype = struct.unpack(order + "I", data[20:24])[0] & 0x0FFFFFFF
    frames, at = [], 24
    while at + 16 <= len(data):
        captured = struct.unpack(order + "I", data[at + 8 : at + 12])[0]
        frames.append((linktype, data[at + 16 : at + 16 + captured]))
        at += 16 + captured
    return frames


def _network(linktype: int, frame: bytes) -> tuple[int, bytes] | None:
    if linktype == ETHERNET and len(frame) >= 14:
        kind, rest = struct.unpack("!H", frame[12:14])[0], frame[14:]
        if kind == 0x8100 and len(rest) >= 4:  # a VLAN tag
            kind, rest = struct.unpack("!H", rest[2:4])[0], rest[4:]
        return kind, rest
    if linktype == LINUX_SLL and len(frame) >= 16:
        return struct.unpack("!H", frame[14:16])[0], frame[16:]
    if linktype == LINUX_SLL2 and len(frame) >= 20:
        return struct.unpack("!H", frame[0:2])[0], frame[20:]
    return None


def _transport(kind: int, packet: bytes) -> tuple[str, str, int, bytes] | None:
    if kind == IPV4 and len(packet) >= 20:
        length = (packet[0] & 0x0F) * 4
        return (str(ipaddress.ip_address(packet[12:16])), str(ipaddress.ip_address(packet[16:20])), packet[9],
                packet[length:])
    if kind == IPV6 and len(packet) >= 40:
        return (str(ipaddress.ip_address(packet[8:24])), str(ipaddress.ip_address(packet[24:40])), packet[6],
                packet[40:])
    return None


def _name(message: bytes, at: int) -> tuple[str, int]:
    """A DNS name at `at`, following compression; and where the name ends in the message."""
    parts, end, jumps = [], None, 0
    while at < len(message) and jumps < 20:
        length = message[at]
        if length == 0:
            at += 1
            break
        if length & 0xC0 == 0xC0:
            end = end or at + 2
            at, jumps = ((length & 0x3F) << 8) | message[at + 1], jumps + 1
            continue
        parts.append(message[at + 1 : at + 1 + length].decode("ascii", "replace"))
        at += 1 + length
    return ".".join(parts).lower(), end or at


def _dns(message: bytes) -> tuple[bool, list[str], dict[str, list[str]]]:
    """Whether it is an answer, the names it asks, and the addresses it gives each name (A and AAAA)."""
    if len(message) < 12:
        return False, [], {}
    flags, questions, answers = struct.unpack("!HHH", message[2:8])
    at, asked, given = 12, [], {}
    for _ in range(questions):
        name, at = _name(message, at)
        asked.append(name)
        at += 4
    for _ in range(answers):
        name, at = _name(message, at)
        if at + 10 > len(message):
            break
        kind, _, _, length = struct.unpack("!HHIH", message[at : at + 10])
        data = message[at + 10 : at + 10 + length]
        if kind in (1, 28) and len(data) in (4, 16):
            given.setdefault(name, []).append(str(ipaddress.ip_address(data)))
        at += 10 + length
    return bool(flags & 0x8000), asked, given


def _server_name(payload: bytes) -> str | None:
    """The SNI of a TLS ClientHello at the start of `payload`; None when it holds none."""
    try:
        if payload[0] != 0x16 or payload[5] != 0x01:
            return None
        at = 9 + 2 + 32
        at += 1 + payload[at]  # session id
        at += 2 + struct.unpack("!H", payload[at : at + 2])[0]  # cipher suites
        at += 1 + payload[at]  # compression methods
        end = at + 2 + struct.unpack("!H", payload[at : at + 2])[0]
        at += 2
        while at + 4 <= end:
            kind, length = struct.unpack("!HH", payload[at : at + 4])
            if kind == 0:
                name_length = struct.unpack("!H", payload[at + 7 : at + 9])[0]
                return payload[at + 9 : at + 9 + name_length].decode("ascii", "replace").lower()
            at += 4 + length
    except (IndexError, struct.error):
        return None
    return None


def _packets(frames: list[tuple[int, bytes]]) -> Iterator[tuple[str, str, int, bytes]]:
    for linktype, frame in frames:
        network = _network(linktype, frame)
        if network is not None and (found := _transport(*network)) is not None:
            yield found


def traffic(frames: list[tuple[int, bytes]], *, inside: list[str]) -> dict:
    """What one container's capture shows it sent: its DNS queries and the addresses answered, the TCP connections it
    began to addresses outside the networks `inside` (CIDRs of the Compose networks), every TLS server name, and every
    TCP packet carrying data exchanged with a unicast address outside them, counted by that address and its port,
    whoever began the connection (`outside_tcp`): a connection opened before the capture started shows no SYN, no name
    lookup and no server name, only its packets. Those without data (a keep-alive probe of an idle connection, its
    acknowledgement, a FIN or RST) carry no request and are counted apart (`outside_tcp_empty`)."""
    networks = [ipaddress.ip_network(n) for n in inside]

    def outside(address: str) -> bool:
        ip = ipaddress.ip_address(address)
        return not ip.is_loopback and not any(ip in n for n in networks if n.version == ip.version)

    queries, resolved, connections, names, peers, empty = [], {}, [], [], {}, {}
    for source, destination, protocol, segment in _packets(frames):
        if protocol == UDP and len(segment) >= 8:
            sport, dport = struct.unpack("!HH", segment[:4])
            if 53 in (sport, dport):
                answer, asked, given = _dns(segment[8:])
                if not answer:
                    queries += asked
                for name, addresses in given.items():
                    resolved.setdefault(name, [])
                    resolved[name] += [a for a in addresses if a not in resolved[name]]
        elif protocol == TCP and len(segment) >= 20:
            sport, dport = struct.unpack("!HH", segment[:4])
            flags, offset = segment[13], (segment[12] >> 4) * 4
            for peer, port in ((destination, dport), (source, sport)):
                if outside(peer) and _unicast(peer):
                    counted = peers if len(segment) > offset else empty
                    counted[f"{peer}:{port}"] = counted.get(f"{peer}:{port}", 0) + 1
                    break
            if flags & SYN and not flags & ACK and outside(destination):
                connections.append({"to": destination, "port": dport})
            if (name := _server_name(segment[offset:])) is not None:
                names.append({"to": destination, "name": name})
    return {"dns_queries": queries, "resolved": resolved, "connections_out": connections, "server_names": names,
            "outside_tcp": peers, "outside_tcp_empty": empty}


def _unicast(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    return not (ip.is_multicast or ip.is_link_local or ip.is_unspecified)


def connections_to(found: dict, host: str) -> list[dict]:
    """The connections to `host` among what `traffic` found: those begun to an address its DNS answers gave, and
    every TLS connection naming it."""
    addresses = set(found["resolved"].get(host.lower(), []))
    by_address = [{**c, "by": "address"} for c in found["connections_out"] if c["to"] in addresses]
    by_name = [{**n, "by": "server name"} for n in found["server_names"] if n["name"] == host.lower() and n["to"] not in addresses]
    return by_address + by_name
