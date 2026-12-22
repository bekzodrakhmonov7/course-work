#!/bin/sh
# N05, part B: what the guide's section 2 asks of the server and gives no command for: "Linux with Docker Engine,
# the Docker Compose plugin and make". Docker by Docker's own instructions for Ubuntu (the apt repository:
# docs.docker.com/engine/install/ubuntu), then make. Run as root or as a user with sudo, in a stock Ubuntu 24.04.
#   sh host-prerequisites.sh            a server (systemd starts Docker)
#   sh host-prerequisites.sh container  a container standing for a server: also git, sudo, iproute2, which a server
#                                       image has, and the Docker daemon started by hand
#   sh host-prerequisites.sh container gpu   and the NVIDIA Container Toolkit by NVIDIA's own instructions
set -eux
SUDO=; [ "$(id -u)" = 0 ] || SUDO=sudo
export DEBIAN_FRONTEND=noninteractive
$SUDO apt-get update
if [ "${1:-}" = container ]; then
    apt-get install -y git sudo iproute2 gnupg
    # A container that runs Docker inside itself (cgroup v2): its own processes are moved into a group of their own
    # and every controller is handed on, as Docker's own docker-in-docker image does (hack/dind), or the inner Docker
    # cannot give a container its memory limit ("unable to apply cgroup configuration").
    if [ -f /sys/fs/cgroup/cgroup.controllers ]; then
        mkdir -p /sys/fs/cgroup/init
        xargs -rn1 < /sys/fs/cgroup/cgroup.procs > /sys/fs/cgroup/init/cgroup.procs 2>/dev/null || :
        sed -e 's/ / +/g' -e 's/^/+/' < /sys/fs/cgroup/cgroup.controllers > /sys/fs/cgroup/cgroup.subtree_control
    fi
fi
$SUDO apt-get install -y ca-certificates curl
$SUDO install -m 0755 -d /etc/apt/keyrings
$SUDO curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
$SUDO chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" | $SUDO tee /etc/apt/sources.list.d/docker.list
$SUDO apt-get update
$SUDO apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
$SUDO apt-get install -y make
if [ "${1:-}" = container ]; then
    if [ "${2:-}" = gpu ]; then
        curl -fsSL https://nvidia.github.io/libnvidia-container/gpgkey | gpg --dearmor -o /usr/share/keyrings/nvidia-container-toolkit-keyring.gpg
        curl -s -L https://nvidia.github.io/libnvidia-container/stable/deb/nvidia-container-toolkit.list \
            | sed 's#deb https://#deb [signed-by=/usr/share/keyrings/nvidia-container-toolkit-keyring.gpg] https://#g' > /etc/apt/sources.list.d/nvidia-container-toolkit.list
        apt-get update
        apt-get install -y nvidia-container-toolkit
        nvidia-ctk runtime configure --runtime=docker
    fi
    pkill dockerd || true
    sleep 2
    nohup dockerd > /var/log/dockerd.log 2>&1 &
    until docker info > /dev/null 2>&1; do sleep 1; done
else
    $SUDO usermod -aG docker "$(id -un)"    # Docker's post-installation step: the guide's commands have no sudo
fi
docker --version && docker compose version && make --version | head -1
