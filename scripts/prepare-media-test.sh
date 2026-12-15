#!/bin/bash
# Prepare a small FAT16 image without mounting it or touching ConfigFS.
set -Eeuo pipefail
umask 077

MEDIA=/var/lib/x96-kvm/media
IMAGE="$MEDIA/vm-test.img"
SIZE=67108864

fail() { echo "ERROR: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Run as root'
for cmd in mkfs.vfat mcopy mtype mdir dd df stat mktemp realpath ln sha256sum cmp; do
    command -v "$cmd" >/dev/null || fail "Missing tool: $cmd"
done

[[ $(realpath -m -- "$MEDIA") == "$MEDIA" ]] || fail 'Unexpected media directory path'
mkdir -p -m 0700 -- "$MEDIA"
[[ $(realpath -e -- "$MEDIA") == "$MEDIA" ]] || fail 'Unexpected media directory path'
[[ $(stat -c '%u:%g:%a' -- "$MEDIA") == '0:0:700' ]] || fail 'Media directory must be root:root mode 0700'
[[ ! -e "$IMAGE" && ! -L "$IMAGE" ]] || fail "Image already exists: $IMAGE"
FREE=$(df -B1 --output=avail "$MEDIA" | tail -n 1)
(( FREE >= SIZE + 67108864 )) || fail 'Need at least 128 MiB free'

WORK=$(mktemp -d -- "$MEDIA/.vm-test.XXXXXXXX")
cleanup() {
    rm -f -- "$WORK/image.img" "$WORK/README.TXT" "$WORK/readback.txt"
    rmdir -- "$WORK"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

printf '%s\n' 'IP-KWMx96 v0.4.0 Virtual Media laboratory test' 'Read-only USB disk test: VM-01' > "$WORK/README.TXT"
dd if=/dev/zero of="$WORK/image.img" bs=1M count=64 conv=excl,fsync status=none
mkfs.vfat -F 16 -n X96KVMTEST "$WORK/image.img"
mcopy -i "$WORK/image.img" "$WORK/README.TXT" ::README.TXT
mdir -i "$WORK/image.img" ::
mtype -i "$WORK/image.img" ::README.TXT > "$WORK/readback.txt"
cmp -- "$WORK/README.TXT" "$WORK/readback.txt"
[[ $(stat -c %s -- "$WORK/image.img") -eq $SIZE ]] || fail 'Unexpected image size'
chmod 0400 -- "$WORK/image.img"
sync -f "$WORK/image.img"
# Atomically publish without replacing an existing file (same filesystem).
ln -T -- "$WORK/image.img" "$IMAGE"
sync -f "$MEDIA"
sha256sum -- "$IMAGE"
printf 'Image ready: %s (%s bytes)\n' "$IMAGE" "$SIZE"
echo 'No USB Gadget changes performed.'
