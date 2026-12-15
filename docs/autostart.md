# v0.3.1 — автозапуск (кандидат)

## Стенд / 2026-12-15

Debian 13.7 ARM64, Linux 6.18.59-meson64, mmcblk1 з boot0/boot1 (ознаки eMMC, 14.7 GiB), root ext4, 9.5 GiB вільно. Пакети, Git і venv збережені після вимкнення; Python 3.13.5, pip check без помилок. Після виправлення підключення MACROSILICON 345f:2131 на xHCI Port 001 (480M), OTG — HID. Індекс capture змінився на /dev/video0; by-id не змінився. USB Gadget відновлено вручну, роль device, три HID-вузли. Це ще не доказ автозапуску. IP змінювався; конкретні адреси не публікуємо.

## Steam Deck: сумісність

Користувач повідомив про успішне виконання 10/10 функціональних тестів із Steam Deck. У KDE Desktop Mode спостерігалася особливість абсолютного позиціонування при різних налаштуваннях дисплеїв. Вибір 800×1280 для другого дисплея відновив правильну роботу. У Game Mode вихід перемикався на Full HD, абсолютна миша працювала очікувано. Не блокувальна проблема; точна причина (орієнтація, масштаб або зіставлення координат у багатомоніторному середовищі) не встановлена. Дескриптори та UI не змінюємо. Не узагальнювати на всі версії SteamOS/моделі доків. Сирі логи кожного тесту не надані.

## Принцип

Gadget — oneshot з RemainAfterExit; створює всі HID-функції в перевіреному порядку і один раз bind UDC або приймає існуючий гаджет після перевірки без перепідключення. Перевіряє дескриптори, атрибути і major:minor через dev функції; configured не є вимогою для запуску. При stop відв'язує UDC, залишає ConfigFS і роль device. При невідомій/частковій конфігурації зупиняється, не очищує її автоматично. Після помилки зберегти журнал; контрольований reboot з від'єднаним HID — шлях до чистого ConfigFS.

Video і web запускаються після спроби підготовки Gadget і можуть залишатися доступними для діагностики, якщо Gadget не готовий. Web зупиняється/перезапускається разом із Gadget (PartOf); без цільового ПК не надає HID до configured. Video повторно запускається при завершенні процесу; hotplug ще тестувати. Порти тільки loopback 8080/8081. Служби поки root, як на ручному стенді; мінімізація привілеїв — окремий етап.

## Установка

На X96 під root, /opt/x96-kvm, гілка feature/autostart. Завершити керування в браузері. Зупинити ручні µStreamer/Uvicorn через Ctrl+C у відповідних сесіях. Перевірити, що порти вільні. Залишити кабелі підключеними, якщо існуючий гаджет справний.

~~~bash
bash scripts/install-services.sh install
systemctl start x96-kvm-gadget.service
systemctl status x96-kvm-gadget.service --no-pager
systemctl start x96-kvm-video.service x96-kvm-web.service
systemctl status x96-kvm-video.service x96-kvm-web.service --no-pager
curl -fsS http://127.0.0.1:8081/status | python3 -m json.tool
~~~

Лише після перевірки відео та HID через браузер увімкнути автозапуск:

~~~bash
systemctl enable x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service
systemctl is-enabled x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service
~~~

Перевірити reboot, холодний старт, відсутній цільовий ПК, повторне підключення USB, відсутній HDMI та відключення карти. Не робити аварійне відключення живлення без резервної копії. Не змінювати U-Boot/DTB без необхідності. SSH-тунель клієнта встановити повторно.

## Діагностика / видалення

~~~bash
systemctl status x96-kvm-gadget x96-kvm-video x96-kvm-web --no-pager
journalctl -b -u x96-kvm-gadget -u x96-kvm-video -u x96-kvm-web --no-pager
ss -lntp
lsusb -t
ls -l /dev/hidg*
~~~

Видалення unit-ів: bash scripts/install-services.sh remove. Gadget залишається unbound; для відновлення — python3 scripts/gadget-service.py start, або після контрольованого reboot на чистому ConfigFS — docs/recovery.md. Не запускати старий cleanup-hid.sh на composite.

Статус: нова реалізація, ще не перевірена на X96. Встановлення не вмикає служби автоматично. Main і попередній вебінтерфейс без змін.

Джерела: [Linux HID Gadget](https://docs.kernel.org/usb/gadget_hid.html), [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html).
