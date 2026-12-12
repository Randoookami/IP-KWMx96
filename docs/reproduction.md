# Відтворення лабораторного прототипу

Команди виконуються під root на окремому тестовому X96 Mini. Не застосовувати до довільного пристрою без перевірки шляхів USB/UDC. Не підключати керований ПК до OTG до перевірки кабелю (див. hardware.md).

## 1. ОС

Джерело: [devmfc/debian-on-amlogic](https://github.com/devmfc/debian-on-amlogic), [релізи](https://github.com/devmfc/debian-on-amlogic/releases). На стенді завантажено Debian 13.7 Trixie ARM64, 6.18.59-meson64 #84 SMP PREEMPT Mon Oct 26 20:58:25 CET 2026. Модель Device Tree: Amlogic gxl (S905X) reference board; SoC ідентифіковано як S905W. Boot /dev/mmcblk1p1, root /dev/mmcblk1p2. Точний файл образу, контрольна сума, активний DTB та тип носія за цими шляхами не підтверджені.

За інструкцією upstream: записати відповідний образ на знімний носій, вибрати рядок box= у boot.config для своєї моделі, завантажитися через reset/update. Upstream попереджає, що зміна multiboot змінює середовище завантажувача; у цьому прототипі такі зміни не документовані. Не виконувати їх для цього етапу. Upstream також вказує, що Wi-Fi X96 Mini не працює; користуємося Ethernet. Змінити стандартні облікові дані, налаштувати SSH-ключі перед тривалою експлуатацією.

~~~bash
apt install -y v4l-utils ustreamer curl python3 python3-venv python3-pip
~~~

## 2. Діагностика і USB Role

~~~bash
cat /etc/os-release
uname -a
cat /proc/device-tree/model; echo
lsusb -t
ls -l /sys/class/udc/
grep -E 'CONFIG_USB_(DWC2|GADGET|CONFIGFS)' /boot/config-$(uname -r)
find -L /proc/device-tree -name dr_mode -exec sh -c 'echo "$1"; tr -d "\000" < "$1"; echo' _ {} \;
cat /sys/class/usb_role/d0078080.usb-role-switch/role
~~~

Після завантаження роль була host, хоча UDC був зареєстрований. Перед перемиканням від'єднати кабель до керованого ПК; залишити карту захоплення у перевіреному Host-порту. Працювати через Ethernet SSH; у другій сесії dmesg -w.

~~~bash
echo device > /sys/class/usb_role/d0078080.usb-role-switch/role
cat /sys/class/usb_role/d0078080.usb-role-switch/role
lsusb -t
ls -l /dev/video* /sys/class/udc/
~~~

Очікувано роль device, карта залишається на xHCI. Попередження Broken manual OTG switch фактично спостерігалося; не вважати його безпечним для всіх ревізій. У разі зависання — від'єднати OTG і виконати контрольоване перезавантаження, не повторювати багаторазове перемикання. Зміна DTB/ядра для досягнутого результату не знадобилася.

## 3. USB клавіатура

~~~bash
bash scripts/test-hid.sh
cat /sys/class/udc/c9100000.usb/function
cat /sys/class/udc/c9100000.usb/state
ls -l /dev/hidg*
~~~

До підключення стан not attached нормальний. Після підключення перевіреного кабелю очікується configured (цей конкретний стан ще не надіслано у журналі, фізичне введення підтверджено). Відкрити Блокнот, увімкнути англійську розкладку, запустити тест і за 3 секунди перевести фокус у Блокнот:

~~~bash
timeout 15s python3 scripts/test-keyboard.py
~~~

Очікуваний текст: x96 mini ip kvm works. Скрипти відтворюють перевірені параметри, не є постійними сервісами. Після перезавантаження повторити створення гаджета, якщо потрібно. Для видалення тестової конфігурації від'єднати кабель до ПК та виконати bash scripts/cleanup-hid.sh (новий допоміжний скрипт, на X96 ще не тестувався; USB Role не змінює).

## 4. Відеотрансляція

~~~bash
v4l2-ctl --list-devices
v4l2-ctl -d /dev/video1 --list-formats-ext
ls -l /dev/v4l/by-id/ /dev/v4l/by-path/
bash scripts/start-video.sh
~~~

Підключити HDMI-вихід ПК до CAP-01. Відеосервер слухає тільки loopback. В іншій сесії на клієнтському ПК:

~~~bash
ssh -N -L 8080:127.0.0.1:8080 root@<KVM_IP>
~~~

Замінити <KVM_IP> на адресу приставки, відкрити http://localhost:8080/stream. Для діагностики на X96 під час активного перегляду:

~~~bash
curl -s http://127.0.0.1:8080/state | python3 -m json.tool
awk '{printf "%.1f °C\n", $1/1000}' /sys/class/thermal/thermal_zone0/temp
~~~

Не відкривати порт 8080 назовні до реалізації авторизації. Зупинка ручної трансляції: Ctrl+C. Запис Device doesn't support setting of HW encoding quality parameters у цьому тесті не перешкодив відео — застосовано якість кодера за замовчуванням.
