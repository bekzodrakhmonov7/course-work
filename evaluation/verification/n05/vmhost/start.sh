#!/bin/sh
# Starts the clean host: Ubuntu Server 24.04 (the cloud image as published), a new disk, at 10.77.0.2.
set -eu
IMAGE_URL=https://cloud-images.ubuntu.com/noble/current/noble-server-cloudimg-amd64.img
cd /vm
[ -f id_ed25519 ] || ssh-keygen -q -t ed25519 -N '' -f id_ed25519
if [ ! -f disk.qcow2 ]; then
    curl -fsSL -o base.img "$IMAGE_URL"
    sha256sum base.img > /work/cloud-image.sha256
    qemu-img convert -O qcow2 base.img disk.qcow2 && qemu-img resize disk.qcow2 "${VM_DISK:-90G}"
    cat > user-data <<EOF
#cloud-config
hostname: cleanhost
users:
  - name: ubuntu
    sudo: ALL=(ALL) NOPASSWD:ALL
    shell: /bin/bash
    ssh_authorized_keys:
      - $(cat id_ed25519.pub)
EOF
    printf 'instance-id: n05-clean-host\nlocal-hostname: cleanhost\n' > meta-data
    cloud-localds seed.img user-data meta-data
fi
ip link add br0 type bridge
ip addr add 10.77.0.1/24 dev br0
ip link set br0 up
ip tuntap add tap0 mode tap
ip link set tap0 master br0
ip link set tap0 up
iptables -t nat -A POSTROUTING -s 10.77.0.0/24 ! -d 10.77.0.0/24 -j MASQUERADE
dnsmasq --interface=br0 --bind-interfaces --dhcp-range=10.77.0.2,10.77.0.2,12h \
    --dhcp-host=52:54:00:77:00:02,10.77.0.2 --log-queries --log-facility=/work/dnsmasq.log
exec qemu-system-x86_64 -enable-kvm -cpu host -smp "${VM_CPUS:-16}" -m "${VM_MEMORY:-18G}" \
    -drive file=disk.qcow2,if=virtio -drive file=seed.img,if=virtio,format=raw \
    -netdev tap,id=n0,ifname=tap0,script=no,downscript=no -device virtio-net-pci,netdev=n0,mac=52:54:00:77:00:02 \
    -display none -serial file:/work/serial.log -monitor none
