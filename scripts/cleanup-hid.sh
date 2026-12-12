#!/bin/bash
# Новий допоміжний скрипт: синтаксис перевірено, на пристрої не тестувався.
# Перед виконанням від'єднати USB кабель до керованого ПК.
set -eu
G=/sys/kernel/config/usb_gadget/x96kvm
[ -d "$G" ] || exit 0
cd "$G"
if [ -n "$(cat UDC)" ]; then printf '\n' > UDC; fi
[ ! -L configs/c.1/hid.usb0 ] || rm configs/c.1/hid.usb0
for path in configs/c.1/strings/0x409 configs/c.1 functions/hid.usb0 strings/0x409; do
    [ ! -d "$path" ] || rmdir "$path"
done
cd /
rmdir "$G"
