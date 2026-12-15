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

Статус: встановлення, прийняття наявного Gadget, запуск служб та автоматичне відновлення після reboot перевірені на X96. Холодний старт без цільового ПК та підключення HID/HDMI після запуску також перевірені. Окреме відключення/повторне підключення USB-карти захоплення, restart/stop та тривала стабільність ще не перевірені. Встановлення не вмикає служби автоматично. Main і попередній вебінтерфейс без змін.

Джерела: [Linux HID Gadget](https://docs.kernel.org/usb/gadget_hid.html), [systemd.service](https://www.freedesktop.org/software/systemd/man/latest/systemd.service.html).


## Результати приймальних випробувань — 2026-12-15

Перевірена реалізація: fd57d558798c19eda9eb9883ae51422e47ef2e7b.

| Перевірка | Результат |
|---|---|
| Інсталятор і перевірка залежностей | PASS |
| Прийняття наявного Gadget без повторної USB-ініціалізації | PASS |
| Перевірка major:minor трьох HID-вузлів | PASS |
| Запуск трьох systemd-служб та браузерне керування | PASS |
| Увімкнення служб через systemctl enable | PASS |
| Контрольований reboot без ручного запуску компонентів | PASS |
| USB role device, UDC configured/high-speed після reboot | PASS |
| Виявлення карти захоплення після reboot | PASS |
| HTTP /status, WebSocket /hid та керування Steam Deck після reboot | PASS |
| systemctl --failed після reboot | 0 failed units |

Після ручного запуску о 12:09–12:10: усі служби active, Gadget прийнято без re-enumeration, loopback-порти 8080/8081, відео 1920×1080/30 FPS, без активного клієнта на момент виміру. Температура 42 °C, MemAvailable 1613824 KiB із 1847308 KiB. systemctl enable підтверджено для всіх трьох служб.

Після reboot, замір о 12:20: uptime 4 хв; усі служби enabled/active, hidg0/1/2 створені о 12:15, MACROSILICON на xHCI Port 001, 480M. UDC configured/high-speed; ready=true. Відеосервер повідомив старт захоплення на монотонній шкалі 14.347 с. Джерело онлайн, 1920×1080, HW MJPEG, захоплення/черга/клієнт 30/30/30 FPS, один клієнт; 43 °C, MemAvailable 1611344 KiB із 1847308 KiB, load 0.35/0.30/0.13. WebSocket прийнятий, фактичну працездатність підтвердив користувач. Журнал із хвоста boot не містить повного журналу Gadget; автоматичне створення підтверджене станом після reboot та відсутністю ручного запуску за процедурою тесту. Попередження про недоступне налаштування HW JPEG quality не блокує відео.

Збережено лише технічний підсумок, без адрес, ідентифікаторів клієнтів чи необроблених журналів.

Наступні випробування: окреме відключення/відновлення HID, HDMI і USB-карти захоплення під час роботи; контрольований restart служб. Не виконувати аварійне знеструмлення без резервної копії. BIOS/UEFI, відновлення при фізичному обриві зі затиснутою клавішею, безпека та тривала стабільність залишаються відкритими.


## Холодний запуск без цільового ПК — 2026-12-15

Після коректного вимкнення ОС, відключення живлення та від'єднання HID/HDMI від Steam Deck (USB-карта захоплення залишалась на X96) виконано повторну подачу живлення. Усі три служби active, USB role device, три HID-вузли створені о 12:22. Журнал Gadget: Starting 12:22:23, Creating composite gadget, Verified: hidg0 keyboard, hidg1 relative, hidg2 absolute, UDC state: not attached, Finished 12:22:24. Отже, створення з чистого стану підтверджено безпосередньо журналом.

HTTP /status доступний: udc=not attached, speed=UNKNOWN, ready=false, active=false — очікувано без USB-з'єднання з цільовим ПК. UVC source online, 1920×1080, HW MJPEG, captured_fps=30, клієнтів 0; online характеризує UVC-кадри, а не обов'язково наявність HDMI-сигналу. Температура 41 °C, MemAvailable 1620492 KiB із 1847308 KiB, load 0.66/0.29/0.10.

Після підключення Steam Deck користувач підтвердив відновлення відео та HID без перезапуску служб за процедурою тесту; окремого журналу після підключення не надано. PASS для cold boot без цільового ПК та первинного підключення після boot. Це не тест аварійного знеструмлення або повторного підключення самої USB-карти захоплення.
