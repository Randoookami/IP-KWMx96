#!/bin/bash
# Відтворення робочого лабораторного скрипта /root/test-hid.sh.
set -e
G=/sys/kernel/config/usb_gadget/x96kvm
UDC=c9100000.usb
ROLE=/sys/class/usb_role/d0078080.usb-role-switch/role
if [ "$(cat "$ROLE")" != "device" ]; then
    echo device > "$ROLE"
fi
modprobe libcomposite
modprobe usb_f_hid
mountpoint -q /sys/kernel/config || mount -t configfs none /sys/kernel/config
if [ -d "$G" ]; then
    echo "Gadget already exists: $G" >&2
    exit 1
fi
mkdir "$G"
cd "$G"
echo 0x1d6b > idVendor
echo 0x0104 > idProduct
echo 0x0200 > bcdUSB
echo 0x0100 > bcdDevice
mkdir -p strings/0x409
echo "X96KVM001" > strings/0x409/serialnumber
echo "DIY IP-KVM" > strings/0x409/manufacturer
echo "X96 Mini Keyboard" > strings/0x409/product
mkdir -p configs/c.1/strings/0x409
echo "HID Keyboard" > configs/c.1/strings/0x409/configuration
echo 0xC0 > configs/c.1/bmAttributes
echo 2 > configs/c.1/MaxPower
mkdir functions/hid.usb0
echo 1 > functions/hid.usb0/protocol
echo 1 > functions/hid.usb0/subclass
echo 8 > functions/hid.usb0/report_length
printf '%b' \
    '\x05\x01\x09\x06\xa1\x01\x05\x07' \
    '\x19\xe0\x29\xe7\x15\x00\x25\x01' \
    '\x75\x01\x95\x08\x81\x02\x95\x01' \
    '\x75\x08\x81\x03\x95\x05\x75\x01' \
    '\x05\x08\x19\x01\x29\x05\x91\x02' \
    '\x95\x01\x75\x03\x91\x03\x95\x06' \
    '\x75\x08\x15\x00\x25\x65\x05\x07' \
    '\x19\x00\x29\x65\x81\x00\xc0' > functions/hid.usb0/report_desc
ln -s functions/hid.usb0 configs/c.1/
echo "$UDC" > UDC
echo "USB HID gadget created successfully"
ls -l /dev/hidg*
echo "USB role:"; cat "$ROLE"
echo "UDC function:"; cat /sys/class/udc/"$UDC"/function
echo "UDC state:"; cat /sys/class/udc/"$UDC"/state
