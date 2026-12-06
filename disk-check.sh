#!/bin/sh
# The disk check that `make up` runs on the host (SR-09, ADR-0026): does Docker's data lie on an encrypted device?
#
# It asks Docker for its data directory, findmnt for the device that holds that directory, and lsblk for that device
# and the devices under it; the data is on an encrypted device when one of them is a `crypt` device (LUKS). It says
# "could not check" when the host gives no answer, as on Docker Desktop, whose data lies inside its own virtual
# machine. It warns and never refuses: it always ends with success, so the wiki still starts.

cannot() {
	echo "Disk check: could not check whether Docker's data lies on an encrypted device ($1). See the README, \"Encrypting the disk\"." >&2
	exit 0
}

data=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null) || cannot "Docker did not answer"
[ -n "$data" ] || cannot "Docker did not answer"
[ -d "$data" ] || cannot "Docker's data directory $data is not on this host"
# On btrfs the source names its subvolume after the device, as /dev/sda2[/@]: only the device is kept.
source=$(findmnt --noheadings --output SOURCE --target "$data" 2>/dev/null) || cannot "findmnt gave no device for $data"
source=${source%%\[*}
[ -n "$source" ] || cannot "findmnt gave no device for $data"
devices=$(lsblk --list --noheadings --inverse --output TYPE "$source" 2>/dev/null) || cannot "lsblk did not describe $source"
[ -n "$devices" ] || cannot "lsblk did not describe $source"

if printf '%s\n' "$devices" | grep -qw crypt; then
	echo "Disk check: Docker's data ($data) lies on an encrypted device."
else
	echo "Disk check: WARNING: Docker's data ($data, on $source) is not encrypted: no encrypted device lies under it. A copy of the disk shows the database. See the README, \"Encrypting the disk\"." >&2
fi
exit 0
