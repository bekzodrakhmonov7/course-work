#!/bin/sh
# N05, part B: what a capture taken on the clean host's only link shows left it. sh capture-summary.sh <pcap> <host address>
# Needs tshark. Prints: packets, the addresses outside the host's own network it sent to (with packet counts, TCP
# connections begun, TLS server names) and every DNS name it asked.
pcap=$1; host=$2; net=${3:-$(echo "$host" | sed 's/\.[0-9]*$/.0\/24/')}
echo "packets in the capture: $(tshark -r "$pcap" 2>/dev/null | wc -l)"
echo "packets sent by $host: $(tshark -r "$pcap" -Y "ip.src == $host" 2>/dev/null | wc -l)"
echo "-- destinations outside $net (packets, address):"
tshark -r "$pcap" -Y "ip.src == $host && !(ip.dst == $net)" -T fields -e ip.dst 2>/dev/null | sort | uniq -c
echo "-- TCP connections begun by $host to outside its network (SYN): $(tshark -r "$pcap" -Y "ip.src == $host && !(ip.dst == $net) && tcp.flags.syn == 1 && tcp.flags.ack == 0" -T fields -e ip.dst -e tcp.dstport 2>/dev/null | sort | uniq -c | tr '\n' ';')"
echo "-- TLS server names asked by $host: $(tshark -r "$pcap" -Y "ip.src == $host && tls.handshake.extensions_server_name" -T fields -e tls.handshake.extensions_server_name 2>/dev/null | sort | uniq -c | tr '\n' ';')"
echo "-- DNS names asked by $host:"
tshark -r "$pcap" -Y "ip.src == $host && dns.flags.response == 0" -T fields -e dns.qry.name 2>/dev/null | sort | uniq -c
echo "-- other packets of $host inside its network, by protocol:"
tshark -r "$pcap" -Y "ip.src == $host" -T fields -e _ws.col.Protocol 2>/dev/null | sort | uniq -c | tr '\n' ';'; echo
