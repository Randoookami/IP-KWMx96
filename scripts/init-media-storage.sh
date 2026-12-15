#!/bin/bash
# Initialize an existing, unmounted SD exFAT volume; do not format or edit fstab.
set -Eeuo pipefail
umask 077
MNT=/mnt/kvm-storage
fail() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
[[ $EUID -eq 0 && $# -eq 1 ]] || fail 'Usage: run as root with the SD partition path'
for cmd in lsblk blkid findmnt mountpoint fsck.exfat realpath flock; do
    command -v "$cmd" >/dev/null || fail "Missing tool: $cmd"
done
exec 9>/run/lock/x96-kvm-storage.lock
flock -n 9 || fail 'Storage setup already running'
SD=$(realpath -e -- "$1")
[[ -b "$SD" && $(lsblk -dnro TYPE "$SD") == part ]] || fail 'Expected block partition'
PARENT=$(lsblk -dnro PKNAME "$SD")
[[ -n "$PARENT" && $(cat "/sys/class/block/$PARENT/device/type") == SD ]] || fail 'Not a physical SD card'
[[ $(blkid -p -s TYPE -o value "$SD") == exfat ]] || fail 'Expected exFAT'
UUID=$(blkid -p -s UUID -o value "$SD")
[[ $UUID =~ ^[[:xdigit:]]{4}-[[:xdigit:]]{4}$ ]] || fail 'Unexpected exFAT UUID'
[[ $(realpath -e "/dev/disk/by-uuid/$UUID") == "$SD" ]] || fail 'UUID mapping mismatch'
[[ -z $(lsblk -nr -o MOUNTPOINTS "/dev/$PARENT" | tr -d '[:space:]') ]] || fail 'SD device is in use'
if findmnt -rn -S "$SD" >/dev/null; then fail 'SD already mounted'; fi
[[ $(realpath -m "$MNT") == "$MNT" ]] || fail 'Unexpected mountpoint path'
mkdir -p -m 0700 "$MNT"
mountpoint -q "$MNT" && fail 'Mountpoint already occupied'
[[ -z $(find "$MNT" -mindepth 1 -maxdepth 1 -print -quit) ]] || fail 'Underlying mountpoint is not empty'
echo '========== NON-REPAIR FILESYSTEM CHECK =========='
fsck.exfat -n "$SD"
echo '========== MOUNT STORAGE =========='
mount -t exfat -o rw,nosuid,nodev,noexec,uid=0,gid=0,fmask=0077,dmask=0077 "$SD" "$MNT"
trap 'umount "$MNT"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
[[ $(findmnt -nro SOURCE --mountpoint "$MNT") == "$SD" ]] || fail 'Unexpected mounted source'
[[ $(findmnt -nro FSTYPE --mountpoint "$MNT") == exfat ]] || fail 'Unexpected filesystem'
[[ -d "$MNT/backups" ]] || fail 'Expected backup directory missing; refusing setup'
[[ ,$(findmnt -nro OPTIONS --mountpoint "$MNT"), == *,rw,* ]] || fail 'Storage not writable'
mkdir -p -- "$MNT/media/iso" "$MNT/media/img" "$MNT/media/.staging"
for dir in "$MNT/media" "$MNT/media/iso" "$MNT/media/img" "$MNT/media/.staging"; do
    [[ $(stat -c '%u:%g:%a' "$dir") == 0:0:700 ]] || fail "Unexpected directory mode: $dir"
done
PROBE=$(mktemp "$MNT/media/.staging/.write-test.XXXXXXXX")
printf '%s\n' 'IP-KWMx96 storage write test' > "$PROBE"
sync -f "$PROBE"
[[ $(cat "$PROBE") == 'IP-KWMx96 storage write test' ]] || fail 'Readback mismatch'
rm -- "$PROBE"
sync -f "$MNT"
echo '========== STORAGE =========='
df -hT "$MNT"
ls -ld "$MNT/media" "$MNT/media/iso" "$MNT/media/img" "$MNT/media/.staging"
umount "$MNT"
trap - EXIT
echo 'Storage initialization: PASS; unmounted'
echo 'Suggested fstab entry (local only; not installed):'
printf 'UUID=%s %s exfat rw,nofail,nosuid,nodev,noexec,uid=0,gid=0,fmask=0077,dmask=0077,x-systemd.device-timeout=5s,x-systemd.mount-timeout=15s 0 0\n' "$UUID" "$MNT"
