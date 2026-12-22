# The computer the clean host (a virtual machine) runs on and is looked at from: qemu, a bridge, a DHCP and DNS
# server that logs every name asked, nmap, tcpdump, ssh. Nothing of it is in the clean host.
FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    qemu-system-x86 qemu-utils cloud-image-utils dnsmasq iproute2 iptables openssh-client nmap tcpdump tshark curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY start.sh /start.sh
ENTRYPOINT ["/bin/sh", "/start.sh"]
