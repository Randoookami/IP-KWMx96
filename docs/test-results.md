# Журнал випробувань · 2026-12-12

Джерело: виводи команд і скриншоти користувача у робочій розмові. Нижче компактні витяги, а не повний журнал.

| Тест | Статус | Доказ |
|---|---|---|
| T01 Debian | PASS | Debian 13.7, aarch64, Linux 6.18.59-meson64 |
| T02 UVC | PASS | 345f:2131, uvcvideo, 480M |
| T03 UDC | PASS | /sys/class/udc/c9100000.usb |
| T04 Role | PASS | host → device, карта лишилася на USB Host |
| T05 HID ConfigFS | PASS | /dev/hidg0, UDC function x96kvm |
| T06 Відео | PASS | Full HD MJPEG через µStreamer та SSH-тунель |
| T07 FPS | PASS | captured/queued/client FPS = 30, один клієнт |
| T08 Фізична клавіатура | PASS | a, далі повний текст у Блокноті Windows |
| T09 Відео + фізичний HID одночасно | OPEN | Потрібен контрольований тест з обома активними каналами |
| T10 BIOS/UEFI, миша, ISO, 24/7 | OPEN | Не виконано / немає результату |

## USB

~~~text
DWC2 c9100000: peripheral
DWC3 c9000000: host
USB glue d0078080: host (Device Tree)
role switch: device (runtime після echo device)
maximum_speed: high-speed
~~~

~~~text
CONFIG_USB_DWC2=y
CONFIG_USB_DWC2_DUAL_ROLE=y
CONFIG_USB_GADGET=y
CONFIG_USB_CONFIGFS=m
CONFIG_USB_CONFIGFS_F_HID=y
CONFIG_USB_CONFIGFS_MASS_STORAGE=y
~~~

~~~text
dwc3-meson-g12a d0078080.usb: Broken manual OTG switch
dwc3-meson-g12a d0078080.usb: switching to Device Mode
dwc2 c9100000.usb: bound driver configfs-gadget.x96kvm
~~~

~~~text
USB HID gadget created successfully
/dev/hidg0
USB role: device
UDC function: x96kvm
UDC state: not attached (до кабелю)
~~~

## Відео

/dev/video0 — Amlogic Video Decoder; /dev/video1 — UVC Video Capture; /dev/video2 — додатковий UVC-вузол без переліку форматів (імовірно метадані, не підтверджено).

| Роздільна здатність | MJPEG, заявлений максимум | YUYV, заявлений максимум |
|---|---:|---:|
| 1920×1080 | 50 | 10 |
| 1600×1200 | 50 | 10 |
| 1360×768 | 60 | 15 |
| 1280×1024 | 60 | 15 |
| 1280×960 | 60 | 15 |
| 1280×720 | 60 | 20 |
| 1024×768 | 60 | 20 |
| 800×600 | 60 | 30 |
| 640×480 | 60 | 60 |

Максимуми є оголошеними режимами V4L2, не результатами тестів. Реальний перевірений режим — 1920×1080, 30 FPS. Статистика одного клієнта (скорочена, ідентифікатор клієнта опущено):

~~~json
{"ok":true,"result":{"encoder":{"type":"HW","quality":0},"source":{"resolution":{"width":1920,"height":1080},"online":true,"desired_fps":30,"captured_fps":30},"stream":{"queued_fps":30,"clients":1,"clients_stat":{"client":{"fps":30}}}}}
~~~

Це показники сервера, а не виміряна частота відображення монітора або затримка end-to-end. quality: 0 не означає нульову якість зображення — якість кодера за замовчуванням.

## Ресурси

| Показник | Замір |
|---|---|
| CPU0/1/2/3 | 27.1 / 6.0 / 14.8 / 27.6% |
| Середнє по 4 ядрах | 18.875% (≈18.9%) |
| RAM | 129 MiB з 1.76 GiB (≈7%) |
| Температура | 41.0 °C |
| Load average | 0.50 / 0.26 / 0.10 |
| Ethernet link | 100 Mbps Full Duplex |

Це точкові заміри короткого сеансу; не оцінка 24/7, пропускної здатності або стабільності.

## Фізичний HID

Відправка восьмибайтового Boot Keyboard report із usage 0x04, потім нульового report дала символ a у Windows. Подальший тест із послідовністю клавіш відобразив x96 mini ip kvm works у Блокноті (скриншот користувача). Успішно без агента на ПК. Окремий запис стану configured, швидкості UDC після підключення та одночасного відео ще потрібний.
