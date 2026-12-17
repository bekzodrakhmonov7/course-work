"""The network log of the model-policy suite: a capture of one container read for its DNS queries, its TCP
connections begun (SYN) to addresses outside the Compose networks, and the server names of its TLS connections."""

import ipaddress
import struct

from evaluation.harness.pcap import read_capture, traffic


def ipv4(src, dst, protocol, payload):
    header = struct.pack(
        "!BBHHHBBH4s4s", 0x45, 0, 20 + len(payload), 0, 0, 64, protocol, 0,
        ipaddress.ip_address(src).packed, ipaddress.ip_address(dst).packed,
    )
    return header + payload


def tcp(sport, dport, flags, payload=b""):
    return struct.pack("!HHIIBBHHH", sport, dport, 1, 0, 5 << 4, flags, 65535, 0, 0) + payload


def udp(sport, dport, payload):
    return struct.pack("!HHHH", sport, dport, 8 + len(payload), 0) + payload


def dns_query(name, ident=7):
    question = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack("!HH", 1, 1)
    return struct.pack("!HHHHHH", ident, 0x0100, 1, 0, 0, 0) + question


def dns_answer(name, address, ident=7):
    question = b"".join(bytes([len(p)]) + p.encode() for p in name.split(".")) + b"\0" + struct.pack("!HH", 1, 1)
    answer = b"\xc0\x0c" + struct.pack("!HHIH", 1, 1, 60, 4) + ipaddress.ip_address(address).packed
    return struct.pack("!HHHHHH", ident, 0x8180, 1, 1, 0, 0) + question + answer


def client_hello(server_name):
    name = server_name.encode()
    sni = struct.pack("!HBH", len(name) + 3, 0, len(name)) + name
    extensions = struct.pack("!HH", 0, len(sni)) + sni
    body = (
        b"\x03\x03" + b"\0" * 32 + b"\0" + struct.pack("!H", 2) + b"\x13\x01" + b"\x01\x00"
        + struct.pack("!H", len(extensions)) + extensions
    )
    handshake = b"\x01" + len(body).to_bytes(3, "big") + body
    return b"\x16\x03\x01" + struct.pack("!H", len(handshake)) + handshake


def ethernet(packet):
    return b"\0" * 12 + b"\x08\x00" + packet


def sll2(packet):
    # Linux cooked capture v2 (tcpdump -i any): protocol, reserved, interface, ARPHRD, packet type, address.
    return struct.pack("!HHIHBB8s", 0x0800, 0, 1, 1, 4, 6, b"\0" * 8) + packet


def pcap(frames, linktype=1):
    header = struct.pack("<IHHiIII", 0xA1B2C3D4, 2, 4, 0, 0, 65535, linktype)
    return header + b"".join(struct.pack("<IIII", 1, 0, len(f), len(f)) + f for f in frames)


def test_a_capture_gives_its_dns_queries_its_connections_out_and_their_server_names():
    frames = [
        ethernet(ipv4("172.20.0.5", "127.0.0.11", 17, udp(5000, 53, dns_query("api.anthropic.com")))),
        ethernet(ipv4("127.0.0.11", "172.20.0.5", 17, udp(53, 5000, dns_answer("api.anthropic.com", "160.79.104.10")))),
        ethernet(ipv4("172.20.0.5", "160.79.104.10", 6, tcp(40000, 443, 0x02))),
        ethernet(ipv4("172.20.0.5", "160.79.104.10", 6, tcp(40000, 443, 0x18, client_hello("api.anthropic.com")))),
        # Inside the Compose network: the database, not counted as out.
        ethernet(ipv4("172.20.0.5", "172.20.0.2", 6, tcp(40001, 5432, 0x02))),
        # An answer to a connection begun from outside (SYN and ACK) is not one begun.
        ethernet(ipv4("172.20.0.5", "8.8.8.8", 6, tcp(443, 50000, 0x12))),
    ]

    found = traffic(read_capture(pcap(frames)), inside=["172.20.0.0/16"])

    assert found["dns_queries"] == ["api.anthropic.com"]
    assert found["resolved"] == {"api.anthropic.com": ["160.79.104.10"]}
    assert found["connections_out"] == [{"to": "160.79.104.10", "port": 443}]
    assert found["server_names"] == [{"to": "160.79.104.10", "name": "api.anthropic.com"}]


def test_the_cooked_capture_of_any_interface_is_read_too():
    frames = [sll2(ipv4("10.1.0.3", "1.2.3.4", 6, tcp(40000, 443, 0x02)))]

    found = traffic(read_capture(pcap(frames, linktype=276)), inside=["10.1.0.0/24"])

    assert found["connections_out"] == [{"to": "1.2.3.4", "port": 443}]


def test_connections_to_a_providers_host_are_those_to_its_addresses_or_named_by_it():
    from evaluation.harness.pcap import connections_to

    found = {
        "resolved": {"api.anthropic.com": ["160.79.104.10"]},
        "connections_out": [{"to": "160.79.104.10", "port": 443}, {"to": "9.9.9.9", "port": 443}],
        "server_names": [{"to": "9.9.9.9", "name": "api.anthropic.com"}],
        "dns_queries": ["api.anthropic.com"],
    }

    assert connections_to(found, "api.anthropic.com") == [
        {"to": "160.79.104.10", "port": 443, "by": "address"},
        {"to": "9.9.9.9", "name": "api.anthropic.com", "by": "server name"},
    ]


def test_every_tcp_packet_of_data_with_a_unicast_outside_address_is_counted_by_that_address_whoever_began():
    frames = [
        # A connection opened before the capture: no SYN, no lookup, no server name; only its packets.
        ethernet(ipv4("160.79.104.10", "172.20.0.5", 6, tcp(443, 48358, 0x18, b"answer"))),
        ethernet(ipv4("172.20.0.5", "160.79.104.10", 6, tcp(48358, 443, 0x18, b"data"))),
        # A keep-alive probe of an idle connection and its acknowledgement: no data, counted apart.
        ethernet(ipv4("172.20.0.5", "160.79.104.10", 6, tcp(48358, 443, 0x10))),
        ethernet(ipv4("160.79.104.10", "172.20.0.5", 6, tcp(443, 48358, 0x10))),
        # Inside the Compose network, multicast and link-local: not counted.
        ethernet(ipv4("172.20.0.5", "172.20.0.2", 6, tcp(40001, 5432, 0x18))),
        ethernet(ipv4("172.20.0.5", "239.255.255.250", 6, tcp(40002, 1900, 0x02))),
        ethernet(ipv4("172.20.0.5", "169.254.1.1", 6, tcp(40003, 80, 0x02))),
    ]

    found = traffic(read_capture(pcap(frames)), inside=["172.20.0.0/16"])

    assert found["outside_tcp"] == {"160.79.104.10:443": 2}
    assert found["outside_tcp_empty"] == {"160.79.104.10:443": 2}
    assert "160.79.104.10" not in [c["to"] for c in found["connections_out"]]
