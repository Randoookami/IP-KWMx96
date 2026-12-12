#!/usr/bin/env python3
# Лабораторний тест: фокус у Блокноті тестового ПК, англійська розкладка.
import time

text = "x96 mini ip kvm works"
time.sleep(3)
with open("/dev/hidg0", "wb", buffering=0) as hid:
    for char in text:
        if char == " ":
            key = 44
        elif "a" <= char <= "z":
            key = ord(char) - ord("a") + 4
        elif "1" <= char <= "9":
            key = ord(char) - ord("1") + 30
        elif char == "0":
            key = 39
        else:
            continue
        hid.write(bytes([0, 0, key, 0, 0, 0, 0, 0]))
        time.sleep(0.05)
        hid.write(bytes(8))
        time.sleep(0.05)
