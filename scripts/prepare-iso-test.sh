#!/bin/bash
# Build a small non-bootable ISO9660 laboratory image; no gadget operations.
set -Eeuo pipefail
umask 077
MEDIA=/var/lib/x96-kvm/media
ISO="$MEDIA/vm-test.iso"
fail() { echo "ERROR: $*" >&2; exit 1; }
[[ $EUID -eq 0 ]] || fail 'Run as root'
for cmd in xorriso blkid realpath stat mktemp ln cmp sha256sum; do
    command -v "$cmd" >/dev/null || fail "Missing tool: $cmd"
done
[[ $(realpath -e -- "$MEDIA") == "$MEDIA" ]] || fail 'Unexpected media directory'
[[ $(stat -c '%u:%g:%a' -- "$MEDIA") == '0:0:700' ]] || fail 'Invalid media directory'
[[ ! -e "$ISO" && ! -L "$ISO" ]] || fail 'ISO already exists'
WORK=$(mktemp -d -- "$MEDIA/.iso-test.XXXXXXXX")
trap 'rm -rf -- "$WORK"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
mkdir "$WORK/tree"
printf '%s\n' 'IP-KWMx96 v0.4.0 Virtual Media laboratory test' 'Read-only USB CD-ROM test' > "$WORK/tree/README.TXT"
# Ensure the CD-ROM image exceeds the kernel minimum of 300 x 2048 bytes.
dd if=/dev/zero of="$WORK/tree/PADDING.BIN" bs=1M count=1 status=none
xorriso -as mkisofs -R -V X96KVMCD -o "$WORK/test.iso" "$WORK/tree"
SIZE=$(stat -c %s -- "$WORK/test.iso")
(( SIZE >= 614400 && SIZE <= 16777216 && SIZE % 2048 == 0 )) || fail 'Unexpected ISO size'
[[ $(blkid -p -s TYPE -o value "$WORK/test.iso") == iso9660 ]] || fail 'Not ISO9660'
xorriso -osirrox on -indev "$WORK/test.iso" -extract /README.TXT "$WORK/readback.txt"
cmp -- "$WORK/tree/README.TXT" "$WORK/readback.txt"
chmod 0400 "$WORK/test.iso"
sync -f "$WORK/test.iso"
ln -T -- "$WORK/test.iso" "$ISO"
sync -f "$MEDIA"
sha256sum "$ISO"
printf 'ISO ready: %s (%s bytes)\n' "$ISO" "$SIZE"
echo 'No USB Gadget changes performed.'
