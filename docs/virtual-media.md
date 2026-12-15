# v0.4.0 — Virtual Media: лабораторний план

Статус 2026-12-15: підготовка, фізичний тест Mass Storage ще не виконано.
База: перевірений код fd57d558798c19eda9eb9883ae51422e47ef2e7b, документація c2c18522ddbbdf281baf2d4022bde401e3ebd283. Гілка feature/virtual-media створена з останнього коміту feature/autostart. Не змінюємо попередні гілки та штатний автозапуск на цьому кроці.

## VM-00 — резервування та preflight

- Зберегти локальні зміни (якщо є), перевірити git status, HEAD, installed units та працездатність v0.3.1.
- Підготувати зовнішній носій із вільним місцем не меншим за точний розмір eMMC user area плюс запас для boot0/boot1 і метаданих; файлова система має підтримувати файли понад 4 GiB. Рекомендовано носій від 32 GB.
- Перевага — offline raw backup із незалежно завантаженої ОС, якщо безпечний спосіб такого завантаження підтверджено. Не змінювати U-Boot, DTB, ядро або eMMC для підготовки backup. Не вважати dd змонтованого активного root консистентним offline backup.
- Ідентифікувати eMMC заново за lsblk/sysfs, не припускати сталість mmcblk1 в іншій ОС. Зберегти весь user area, окремо доступні для читання boot0/boot1, схему розділів, розміри та SHA-256; не записувати в boot partitions, не змінювати force_ro. RPMB/EXT_CSD та процедура відновлення потребують окремої оцінки; не обіцяти гарантовану bootable копію.
- Зберігати backup поза GitHub, із обмеженим доступом. Перевірити розміри та контрольні суми, не проводити пробне відновлення на єдиному робочому eMMC.
- Зібрати read-only діагностику UDC, функцій ConfigFS, стану служб, доступності mkfs.vfat/mtools, сховища. DebugFS читати, якщо вже змонтовано; відсутність переліку endpoint-ів не є доказом їх відсутності.
- Не переходити до bind четвертої функції, доки резервування та шлях rollback не погоджені за фактичними даними.

## VM-01 — перший тест (заплановано)

Mass Storage потребує bulk IN та bulk OUT на додачу до endpoint-ів HID. Наявність модуля не підтверджує достатність endpoint-ів UDC. Зберегти точні HID descriptors та порядок створення функцій.

Використати окремий новий звичайний файл 64 MiB з FAT і контрольним текстом, підготовлений без mount на X96 (mtools або інший перевірений спосіб). Каталог /var/lib/x96-kvm/media/ — root-only на лабораторному етапі. Не використовувати блокові пристрої або системний диск як backing file. Не змінювати образ під час експорту.

План контрольованої процедури: закрити керування, від'єднати перевірений OTG-кабель від цільового ПК, зупинити web та gadget у штатній конфігурації, перевірити unbound UDC. Окремий лабораторний сценарій має валідувати базовий HID, створити mass_storage.media та lun.0, встановити removable=1, cdrom=0, ro=1 перед file, додати конфігураційне посилання після трьох HID, виконати bind і перевірити HID major:minor. Образ лише read-only. Служби, що Wants gadget, не запускати поверх експериментальної конфігурації через штатний gadget-service.py; для тесту web використовувати контрольований тимчасовий запуск на loopback або окремий узгоджений runtime override. Не залишати двох web-процесів. Video залишити штатним, якщо активний; врахувати його Wants gadget при запуску. Точний сценарій та його перевірка — наступний крок після VM-00.

Rollback: закрити керування, відмонтувати носій на цільовому ПК, від'єднати OTG, зупинити лабораторний web, unbind UDC, вилучити лише власне посилання Mass Storage, закрити LUN та видалити лише mass_storage.media, перевірити первинний HID і запустити штатні служби. Якщо стан неоднозначний, не видаляти сторонні об'єкти; контрольований reboot зі штатним кодом/units і від'єднаним OTG має створити чистий ConfigFS. Повний rollback ще не перевірено.

## Критерії VM-01 (усі PENDING)

| Перевірка | Статус |
|---|---|
| Bind UDC з 3 HID + Mass Storage | PENDING |
| Виявлення USB disk на Steam Deck, читання контрольного файлу | PENDING |
| Read-only підтверджено на host | PENDING |
| Клавіатура, relative/absolute mouse, кнопки та scroll | PENDING |
| MJPEG під час читання образу | PENDING |
| Повернення до штатного HID і служб | PENDING |

Після успіху окремо тестувати eject/insert через lun.0/file, зміну типу CD-ROM/USB disk, ISO boot в BIOS/UEFI. Підтримка online зміни режиму не припускається до перевірки. Потім адаптувати validate/start/stop, API, UI, ліміти сховища та MJPEG reconnect. Порти 8080/8081 лишаються loopback; не публікувати сирі журнали з приватними даними.

Джерела: [Linux Mass Storage Gadget](https://docs.kernel.org/usb/mass-storage.html), [ConfigFS Gadget](https://docs.kernel.org/usb/gadget_configfs.html).

## VM-00 — preflight results, 2026-12-15

Source: operator-provided diagnostic output and confirmation of newly inserted microSD.

- Local checkout feature/autostart at fd57d558798c19eda9eb9883ae51422e47ef2e7b, clean working tree. Debian 13.7, Linux 6.18.59-meson64.
- Three services active/enabled, zero failed units. UDC c9100000.usb, dwc2 driver, configured/high-speed, role device, gadget x96kvm. HID report lengths 8/4/6, no_out_endpoint 0/1/1 respectively, major:minor mapping 236:0/1/2 on this boot only.
- Existing configuration needs 3 interrupt IN and 1 interrupt OUT; planned Mass Storage adds 1 bulk IN and 1 bulk OUT. DebugFS listing returned no output; available endpoint/FIFO resources not yet established. No Mass Storage bind attempted.
- UVC on xHCI 480M; status HW MJPEG 1920x1080, capture/queue/client 30 FPS, one video client, HID ready=true/active=false. SoC 43 C, MemAvailable 1607192 KiB, root free 9.5 GiB.
- eMMC user area mmcblk1: 15758000128 bytes; boot0 and boot1: 4194304 bytes each, read-only. Total 15766388736 bytes. Root ext4 on p2, boot vfat on p1.
- Operator added microSD, mmcblk0 with mmcblk0p1 exFAT, reported 50 GiB by lsblk, unmounted. Actual free space and card identity via sysfs pending. Do not format. Candidate backup destination and possible future media store; backups must also be copied off-device, and must not be exposed through Virtual Media API.
- mkfs.vfat, losetup, dd, gzip, zstd and sha256sum available. mtools, sfdisk, mmc utilities absent. No package or working code changes performed.
- Offline backup preferred: upstream documents booting from USB/SD using vendor U-Boot without installing multiboot; exact boot path on this device remains unverified. Use separate USB boot media if feasible and keep the microSD as destination. Do not run multiboot setup or eMMC install scripts. Verify source identity and unmounted state in recovery OS before imaging. Backup and recovery remain PENDING.

Reference: https://github.com/devmfc/debian-on-amlogic#boot-process

## VM-00 — SD and DWC2 follow-up, 2026-12-15

Operator logs confirm mmcblk0 is SD, mmcblk1 is MMC (016G72). SD partition exFAT, read-only mount succeeded and was unmounted. Capacity 53734277120 bytes; free 53733490688 bytes; used 786432 bytes. Full accessible eMMC raw backup (user area + boot0/boot1) needs 15766388736 bytes, leaving 37967101952 bytes before filesystem overhead/metadata. No formatting or writes to SD contents performed. Backup storage capacity and read-only mount: PASS; backup creation and verification: PENDING.

DWC2 boot log: EPs: 7, dedicated fifos, 712 entries in SPRAM. Upstream gadget.c derives logged count from num_dev_ep + 1 (EP0 included); endpoint directions come separately from dev_ep_dirs. Proposed composite requires 4 IN and 2 OUT non-control endpoints. The count is encouraging but does not establish available directions, usable FIFO allocation or successful enumeration. Actual bind/configuration/data transfer remain PENDING.

CONFIG_USB_DWC2=y, CONFIG_USB_DWC2_DUAL_ROLE=y, CONFIG_DEBUG_FS=y, CONFIG_DEBUG_FS_ALLOW_NONE=y. Attempted debugfs mount failed with unknown filesystem type, consistent with default registration disabled by kernel config. Do not change boot parameters/kernel/DTB just to access debugfs. Regulator lookup warnings already occur with functioning HID; no change proposed.

Next gate: independent USB boot with matching X96 Mini image, verify eMMC partitions are not mounted or used as swap, re-identify devices, then image eMMC to SD. Upstream README describes reset/update button boot without modifying U-Boot environment; this exact unit remains untested for independent USB boot in the current configuration. No bootloader setup/install scripts. Do not publish SD identifiers or raw logs.

References:
- https://code.googlesource.com/linux/torvalds/linux/+/7bcf809b1e7889ab7e75fe1fcf8f1a98332f36d2/drivers/usb/dwc2/gadget.c
- https://linux.googlesource.com/linux/kernel/git/torvalds/linux/+/e34881c84c255bc300f24d9fe685324be20da3d1/lib/Kconfig.debug
- https://github.com/devmfc/debian-on-amlogic/blob/main/README.md

## VM-00 — independent USB boot, 2026-12-15

Operator-provided output directly confirms Debian 13.8, Linux 6.18.64-meson64 aarch64 running from USB /dev/sda2 (ext4 root), /dev/sda1 (vfat boot). This is the independent environment, not an upgrade of the installed Debian 13.7 on eMMC. USB boot: PASS. Exact physical boot sequence was not separately reported.

MMC identity rechecked: mmcblk1 MMC 016G72, user area 15758000128 bytes, p1 536870912 bytes, p2 12146704384 bytes, boot0/boot1 each 4194304 bytes and RO. mmcblk0 SD with exFAT partition mmcblk0p1. Mount listing contains no eMMC or SD partitions; swapon output empty. dd and sha256sum available, partitioning tools fdisk/sfdisk absent. Offline backup preflight: PASS. No backup creation or restore result yet.

Next: verify identities, exact source sizes, absence of mounts/swap again immediately before copying; mount only the SD destination RW, check free bytes, use a new backup directory, copy the three source areas into separate regular files without overwriting, record partition starts/sizes and source SHA-256. Flush and unmount the SD, remount read-only, verify file sizes and all three source-derived hashes; unmount again. Do not write eMMC, boot partitions, RPMB or bootloader configuration. Preserve backup outside device; no upload of images, UUIDs or raw logs to GitHub. Restore test remains unperformed.

## VM-00 — first backup attempt, 2026-12-15

Operator log: safety checks PASS, SD mounted RW with sufficient free space, new backup directory and metadata created. First dd command rejected invalid output flag 'excl' before copying. No successful image or SHA-256 verification yet. Correct GNU dd syntax is conv=excl,fsync (not oflag=excl); locally checked creation and refusal to overwrite an existing test file. Retry with corrected syntax in a new unique directory; retain previous incomplete directory until successful verification. Confirm SD unmounted before retry. The systemd fstab cache hint did not prevent mounting and is unrelated to dd. Backup remains PENDING; no changes to production code or kernel.

## VM-00 — verified offline backup, 2026-12-15

Operator-provided console output confirms corrected retry completed successfully. Independent USB Debian, safety checks PASS; copied eMMC user area (15758000128 bytes, 1796.76 s including flush, 8.8 MB/s), boot0 and boot1 (4194304 bytes each). All expected file sizes passed. SHA-256 calculated directly from the three source devices; SD flushed, unmounted, remounted RO; sha256sum -c returned OK for all three files; final unmount PASS. Total image bytes 15766388736, SD reported 36 GiB free (rounded). Boot0 and boot1 hashes match each other; this establishes equal contents, not their purpose. Backup creation and integrity verification: PASS. Raw images, checksums, local directory identifiers and raw logs are kept private. No eMMC writes were part of the backup procedure. No restore, EXT_CSD/RPMB capture or off-device copy confirmed yet.

Decision: retain this one-time baseline as a local recovery option; full block backups are not a prerequisite for routine ConfigFS changes. Prioritize reproducible clean Debian installation, dependency management, automated deployment, update/uninstall and tested rollback from Git over device-specific images. Current installer only handles unit files; clean deployment still requires work and testing.

Next: copy the verified backup to independent storage, boot original Debian 13.7 / 6.18.59-meson64 from eMMC without USB boot media, confirm existing services and physical KVM operation before any Mass Storage changes. VM-01 remains NOT TESTED.

## VM-00 — return to eMMC, 2026-12-15

Operator logs confirm Debian 13.7, kernel 6.18.59-meson64, root mmcblk1p2, boot mmcblk1p1, local clean feature/autostart at fd57d558798c19eda9eb9883ae51422e47ef2e7b. Three services active, zero failed units, UDC configured/high-speed, role device, all three HID nodes present, capture by-id present on xHCI 480M. HTTP status ready=true/active=false, HW MJPEG 1920x1080 30 FPS capture/queue/client, one client, SoC 44 C, available RAM 1616140 KiB. Return to original OS and server-side preflight PASS. Separate physical HID confirmation after this boot and off-device backup copy not yet supplied. No raw logs or private client identifiers published.

## VM-01.1 — prepare test image (implementation, pending device test)

Added scripts/prepare-media-test.sh. On clean feature/autostart at the verified baseline, fetch feature/virtual-media, check fast-forward ancestry and diff, switch to new branch. Install mtools (mkfs.vfat already present); run script as root. It creates a new 64 MiB FAT16 superfloppy image /var/lib/x96-kvm/media/vm-test.img with volume label X96KVMTEST and README.TXT. No loop mount, no physical block device formatting, no ConfigFS changes or service restarts. Requires root-only directory, checks free bytes and refuses existing target; builds in a temporary directory, verifies text readback and size, publishes without overwriting, sets file mode 0400 and prints SHA-256. Actual USB read-only protection requires lun.0/ro=1 during next test; file mode alone is not a substitute. For this small test use eMMC root; SD remains unmounted and backup isolated. Later media storage on SD is a separate design step.

Local checks: bash -n, GNU dd conv=excl and ln -T no-overwrite behavior on temporary files PASS. Full FAT/mtools workflow and target hardware not tested here. On X96, verify output, file size, FAT type, README.TXT readback and unchanged service status. Do not add Mass Storage yet.

## VM-01.2 — image preparation on X96, 2026-12-15

Operator log confirms clean switch to feature/virtual-media at a34141f0fc3533e22f4e5945978c041de0b8c4a7. Only documentation and new preparation script differed from the verified implementation. Installed mtools 4.0.48-1 arm64 (0 upgraded, 1 newly installed); apt PDiff fallback completed, repository version notice 13.7 to 13.8 is not an OS upgrade. Script exited successfully. FAT16 67108864 bytes, label X96KVMTEST, root-owned directory 0700, file 0400, README.TXT 78 bytes with expected text; SHA-256 printed by script matched subsequent independent hash of file. Three original HID functions unchanged; all standard services active, UDC configured, zero failed units. Image creation/verification and server-side regression: PASS. Physical HID regression confirmation not yet supplied. No image UUID/hash or private logs published.

## VM-02 — controlled first composite bind (implementation, pending hardware test)

scripts/virtual-media-lab.py uses existing baseline validator and HID node checker without editing their implementation. Actions: preflight (read-only ConfigFS inspection), start (requires standard services inactive and UDC unbound), status, stop (unbind, unlink and remove only experimental mass_storage.media, revalidate baseline). Fixed regular 64 MiB test image, root ownership/modes checked; removable=1, cdrom=0, ro=1 set before backing file; readback checked before linking. Failure during setup attempts removal of own function and leaves original configuration unbound. No persistent units, boot settings, kernel, DTB, HID descriptors or VID/PID changed. Python syntax compilation on development environment passed; ConfigFS and systemd workflow have not been executed there or on target.

Before testing, confirm physical baseline HID works, close browser control, disconnect OTG from target while keeping Ethernet SSH, run preflight, then stop standard web/video/gadget together. Run lab start; reconnect target only after bind success, inspect UDC configured/high-speed, host lsusb/lsblk and read-only disk. During first bind stage video and web intentionally stopped. Do not start standard web/video during lab because Wants can pull in the strict baseline gadget unit. Subsequent simultaneous tests will use isolated transient web/video units (loopback) or a separately reviewed integration. Never restart normal gadget over lab configuration.

Rollback: unmount/eject test disk on host, disconnect OTG; ensure any lab video/web units stopped, then run lab stop and start original gadget/video/web units. If failure or unknown ConfigFS shape, collect logs and use a normal controlled reboot with OTG disconnected; enabled original units recreate baseline from empty ConfigFS. No blanket ConfigFS removal or kernel changes. Bind, enumeration, media read, HID/video concurrency and rollback remain PENDING.

Kernel reference: https://docs.kernel.org/usb/gadget-testing.html (Mass Storage ConfigFS).

## VM-02 / VM-03 — first composite bind and host read, 2026-12-15

Evidence: operator console output at 77ca9e69af5ac141dcd1b0eb835ae8c19da9be81 and photographs of Steam Deck Desktop Mode. Local Python syntax check and preflight succeeded. Standard gadget/video/web units were enabled and became inactive before the test; UDC was unbound. Laboratory start succeeded, verified HID major:minor mapping, four function directories and four configuration links. After reconnect, UDC configured/high-speed; removable=1, cdrom=0, ro=1, backing file vm-test.img. Kernel logged Mass Storage Function and successful DWC2 bind/enumeration. Initial "(no medium)" message is from LUN creation before backing file assignment; final LUN readback and host data read confirm media present. No endpoint allocation error appears in supplied log.

Host photos show three HID interfaces and Mass Storage on the same USB device at 480M (usbhid and usb-storage), removable read-only 64 MiB vfat disk labelled X96KVMTEST (RO=1, RM=1). Dolphin/Kate opened README.TXT from the mounted disk and displayed the expected two lines. Bind, host enumeration, read-only reported at both ends, FAT16 mount/read: PASS. Actual rejected write, full image transfer/hash on host, simultaneous functional HID+video+storage, rollback, ISO boot, eject/reinsert and long-duration tests: PENDING. Do not claim three HID devices were functionally exercised based only on enumeration. No raw logs/photos or device identifiers published.

A separate boot-time FAT-fs warning for mmcblk1p1 (/boot) reports previous improper unmount; it precedes lab bind and is not evidence of a Virtual Media failure. Check offline with fsck.vfat -n on the identified unmounted boot partition after lab rollback, before any repair; never repair a mounted filesystem. Existing debugfs/regulator/OTG warnings are not new lab allocation failures.

### VM-03.1 — concurrent functional test (planned)

Keep the current bound lab gadget and target connected. Standard units remain inactive. Use systemd-run --collect with independent transient unit names x96-kvm-lab-video and x96-kvm-lab-web, Type=exec, WorkingDirectory=/opt/x96-kvm, TimeoutStopSec=15s. Use existing scripts/start-video.sh and the same Uvicorn command/options as the standard web unit, both loopback only; do not start standard services. Verify no existing listeners on 8080/8081 before starting; verify /state, /status, UDC configured and original units inactive. SSH tunnel unchanged. Test keyboard, relative and absolute mouse, buttons and wheel, live MJPEG and read-only media simultaneously; optionally read the entire labelled disk on Steam Deck (verify exact size and RO first, no writes) while exercising browser control, compare host hash to X96 file. No persistent service changes. Stop transient web/video before lab stop; unmount host disk and disconnect OTG before rollback. Record actual physical results, not inferred PASS.

## VM-03.1 — full image read and concurrent operation, 2026-12-15

Steam Deck console: 64 MiB USB disk, RO=1, RM=1, vfat X96KVMTEST; direct sequential read of 67108864 bytes completed in 2.24062 s, reported 30.0 MB/s. SHA-256 of the entire host block device matched the original image hash previously measured on X96. Full image read/integrity: PASS (operator-provided console output). This is a single short read measurement, not sustained throughput or a large ISO benchmark.

Correction: the earlier 11/11 checklist claim could not be substantiated by the available operator messages. Full image read and matching SHA-256 are directly confirmed, but separate physical HID/video concurrency confirmation and continuous telemetry remain pending. No explicit rejected-write test, rollback, ISO/CD-ROM or long-duration test yet. No private logs or hashes published.

Next: stop temporary web/video after releasing HID, unmount the test volume on Steam Deck and disconnect OTG, remove only the experimental function with virtual-media-lab.py stop, start the original three services and verify physical baseline. If rollback fails, collect diagnostics before a controlled reboot. Recheck the earlier /boot FAT warning offline; do not repair a mounted volume. Clipboard/text transfer is a separate feature request recorded in roadmap; no implementation in this test.

## VM-03.2 — rollback, 2026-12-15

Operator console confirms temporary services stopped; virtual-media-lab.py stop removed experimental function and validated the three original HID functions with UDC unbound; standard gadget/video/web units restarted active, exactly three HID nodes present (236:0/1/2 on this boot), zero failed units. Test image SHA-256 unchanged. ConfigFS/systemd rollback without reboot: PASS. Physical browser control following target reconnection not separately confirmed. No restore of eMMC required. Prior claim of 11/11 concurrent checklist corrected above; distinguish actual operator evidence from inferred results.

## VM-05.1 — live medium eject/reinsert (implementation, hardware test pending)

Test this before CD-ROM/ISO mode changes to isolate one variable. Extended existing laboratory script with eject/insert actions, serialized by its existing lock. Require normal units inactive, configured bound gadget, known fourth function/link, removable=1, cdrom=0, ro=1, expected HID node mapping; allow only empty LUN or fixed 64 MiB test file. Eject uses newline to lun.0/file, insert writes the fixed verified path; readback and USB/HID status checked. No writes to UDC or other attributes, no service restart, no forced_eject. EBUSY (host prevented removal) is a test result, not a reason to force. Operator must close media files, unmount on target and stop all media I/O before eject; no power-off of composite USB device. Host may keep empty disk node or require re-probe after insertion; verify by label, mount/read and SHA-256, do not assume unchanged /dev/sdX. Verify HID and live video before/after and no host USB re-enumeration via bus/device observation and logs. Reuse transient lab units for concurrent test. Existing standard code untouched. New actions not yet executed or compiled on target. Offline /boot FAT check, independent backup copy, ISO/CD-ROM and production integration remain open.

Reference: https://docs.kernel.org/usb/mass-storage.html ; https://github.com/torvalds/linux/blob/master/drivers/usb/gadget/function/storage_common.c (fsg_store_file).

## VM-03.1 / VM-03.2 — operator confirmation of physical operation

The operator subsequently explicitly confirmed that HID and video worked well together during the Virtual Media experiment, and that browser-based control worked normally after rollback to the original gadget. Concurrent functional HID/video operation with Mass Storage present: PASS (operator confirmation). Physical web control after rollback: PASS (operator confirmation, supplementing the prior ConfigFS/systemd logs). This supersedes the pending physical-confirmation status in the preceding entries. No separately completed 11-item checklist, per-item logs, continuous FPS/latency measurements or explicit confirmation of HID traffic during the exact 2.24-second full-disk read interval was supplied; do not claim those specific results. No new hardware or software changes were made for this documentation update.

Next test: VM-05.1 live eject/reinsert with the existing laboratory script, checking that HID and video remain functional and the USB device does not re-enumerate.

## VM-05.1 — live eject/reinsert verified, 2026-12-15

Operator log confirms the new Python actions compiled on X96. Lab web/video transient units active; initial HTTP check at 3 seconds failed because Uvicorn started listening approximately 4 seconds after systemd start, as subsequent journal and socket listing confirm. HTTP status subsequently succeeded. Use bounded HTTP readiness checks instead of a fixed sleep.

Eject and insert commands both completed successfully, with HID node verification before/after each operation, UDC configured/high-speed, all four functions retained, removable=1, cdrom=0, ro=1. Backing file readback empty after eject and the original fixed IMG after insert. Final status ready=true, active=false at sample time, capture/queue/client 30 FPS at 1920x1080, one client, SoC 43 C. Operator reports all successful. Live disk mode medium replacement: PASS (console and general operator confirmation). Exact uninterrupted HID session, absence of any host-side re-enumeration and host file read after reinsertion not individually logged; do not infer a continuous measurement from snapshots. No raw logs, IPs or session identifiers published.

## VM-04 — CD-ROM / ISO9660 laboratory test (implementation)

Added scripts/prepare-iso-test.sh and start-iso action in scripts/virtual-media-lab.py. Create a small non-bootable ISO9660 image using xorriso, with README.TXT and 1 MiB filler to exceed kernel 300-sector CD-ROM minimum. Verify ISO type, size divisible by 2048, extracted text and SHA-256, publish root-only without overwriting. Fixed path /var/lib/x96-kvm/media/vm-test.iso; only regular root-owned 0400 file with ISO9660 primary descriptor, bounded size and 0700 media directory accepted by lab. Startup config sets removable=1, cdrom=1, ro=1 before backing file and bind. Existing disk-mode start/eject/insert unchanged; live eject/insert remains disk-only at this stage. CD-ROM changes device type as seen by host, so close files/unmount, release HID, disconnect OTG, stop transient units, remove experimental function, start-iso with baseline unbound, then reconnect. Do not change cdrom flag on live attached gadget. Standard service code, kernel, bootloader unchanged. Test host TYPE=rom, ISO9660 label X96KVMCD, 2048 logical sector, read-only file and full hash (if supported by host); BIOS/UEFI boot is a separate later test using a genuine bootable image. Preparation and CD-ROM startup have not yet been executed on device. Rollback as previously tested. References: https://docs.kernel.org/usb/mass-storage.html and https://github.com/torvalds/linux/blob/master/drivers/usb/gadget/function/storage_common.c .

## VM-04.1 — CD-ROM host enumeration, 2026-12-15

Operator-provided Steam Deck console shows one composite device at 480M with interfaces 0–2 bound to usbhid and interface 3 bound to usb-storage. Host recognizes /dev/sr0, TYPE=rom, approximately 1.4 MiB, RO=1, RM=1, TRAN=usb, LOG-SEC=2048, FSTYPE=iso9660, LABEL=X96KVMCD. CD-ROM enumeration and reported read-only geometry: PASS. Filesystem identification implies readable filesystem metadata; full file read, mount, exact source/host size and SHA-256, and functional HID/video in this mode remain pending. No unrelated host disk inventory or raw logs published.

## VM-04.2 — live ISO media operations (implementation)

Extended lab eject/insert to select fixed backing image based on the existing validated cdrom flag (0: vm-test.img; 1: vm-test.iso). Reject unknown flag or backing file, retain removable=1 and ro=1, validate chosen image before insertion, verify cdrom unchanged after operation. No UDC write, no mode change, no forced eject. Disk/optical mode switch remains a separate re-enumeration operation. Linux kernel Mass Storage documentation describes live backing-file changes and host Prevent-Allow Medium Removal behavior: https://docs.kernel.org/usb/mass-storage.html .

Next: while current CD-ROM gadget remains bound, compare exact source file size/hash with host optical block device (read only), mount/read README.TXT; run independent transient video/web units, confirm HTTP readiness, physically exercise HID/video. After host unmount and cessation of media I/O, eject and insert in existing optical mode and repeat host checks. Observe USB bus/device identity and kernel log before/after. Do not assume automatic reprobe; record host behavior. New code not yet compiled or exercised on X96. Standard service implementation unchanged. Non-bootable ISO does not validate BIOS/UEFI boot.

## VM-04.2 — CD-ROM acceptance complete, 2026-12-15

Operator console confirms fast-forward to 40bda63, Python compilation, bound optical configuration (removable=1, cdrom=1, ro=1), exact source and host size 1425408 bytes, 2048-byte optical sectors and identical full SHA-256 on host before and after live operations and source file. Screenshot shows live browser MJPEG displaying the mounted X96KVMCD volume, README.TXT and its expected content. Host topology snapshots retain the same bus/device identity and all four interfaces. X96 eject and insert succeeded, with backing file empty and then the original ISO path, verified HID mapping, configured/high-speed UDC and unchanged flags. HTTP readiness retry succeeded after initial connection refusals; no service restart needed.

Operator explicitly submitted all 11 CD-ROM acceptance items as PASS: full hash, README read, keyboard, relative mouse, absolute mouse, video, eject, HID/video without medium, insert, host rediscovery/read and no USB re-enumeration. Acceptance PASS for this laboratory ISO and target; no continuous kernel trace, long-duration or bootable ISO test supplied. No raw logs, private identifiers, screenshots or hashes published. Disk and optical live backing-file changes verified; mode switching itself still requires controlled re-enumeration in this implementation.

## VM-06 — persistent media storage (planned)

Use the existing microSD exFAT partition without formatting or modifying the verified backup directory. Proposed physical mount /mnt/kvm-storage, separate media/iso and media/img directories (and a private staging directory); backups/ excluded from the media API and never exported. Existing laboratory files in /var/lib/x96-kvm/media on eMMC remain unchanged until integration is tested. Identify the card by filesystem UUID locally for persistent mounting, not a hardcoded mmc index. No UUIDs in the public repo. If storage is absent, wrong or not mounted, media operations must fail closed without falling back to the eMMC mountpoint; HID/video should still work. exFAT ownership/modes come from mount options, not per-file chmod/chown; use root-only mount access in the initial implementation. No persistent mount or API changes yet.

First step: read-only inventory on X96, confirm root/boot on eMMC, microSD identity and unmounted status, optional non-repair fsck.exfat -n, mount RO with nosuid,nodev,noexec and umask=0077, confirm free space and presence of backup directory, unmount. No formatting, no file writes to SD, no copy/delete yet, no service disruption. Copy the verified backup to independent storage if not already done. Offline /boot FAT check remains pending. Next implement persistent optional mount, storage identity validation, directory separation, safe import and mount-absence tests before integrating production gadget/service/API.

## VM-06.1 — read-only SD inventory, 2026-12-15

Operator log confirms root/boot on eMMC, separate SD exFAT partition, safety checks PASS, successful read-only mount with nosuid,nodev,noexec and fmask/dmask=0077. Capacity 53734277120 bytes; used 15767961600; available 37966315520 (about 35.36 GiB). Existing backups/ directory and System Volume Information present; no media directory yet. Clean unmount. No fsck.exfat installed, so filesystem consistency not established; successful mount is not a substitute. No writes to SD or fstab in this test.

## VM-06.2 — initialize existing media storage (implementation)

Added scripts/init-media-storage.sh: explicit SD partition argument; verify actual SD device type, exFAT, UUID mapping, no mounts or swap shown by lsblk, unused empty mountpoint, exclusive setup lock. Requires exfatprogs and successful fsck.exfat -n before RW mount. Verify mounted source, exFAT, existing backups/ and RW status; create only media/iso, media/img, media/.staging; check root ownership and directory modes; write/read/delete a small temporary probe inside staging, flush and unmount. No format, no backup edits, no image export, no service changes or fstab edit. Prints proposed UUID-based fstab line locally. Proposed nofail and bounded device/mount timeouts ensure optional mount is not a boot requirement; actual boot with and without SD remains to be tested. exFAT modes are mount-wide, not independent permissions for individual files. Before any persistent mount or large write, ensure the backup also exists on separate storage. Target script syntax and operation not yet verified. Next: validate filesystem and initialize; then review existing fstab and add optional mount in a separate step, implement runtime storage identity guard before using media API. References: https://manpages.debian.org/trixie/exfatprogs/fsck.exfat.8.en.html ; https://www.freedesktop.org/software/systemd/man/latest/systemd.mount.html .

## VM-06.2 — initialization verified, 2026-12-15

Operator console confirms exfatprogs 1.2.9-1+deb13u1 installed (one new package, zero upgrades), fast-forward to fc93fe6 and Bash syntax check succeeded. init-media-storage.sh completed: fsck.exfat -n reported clean (5 directories, 8 files before initialization); RW mount, root-owned mode 0700 media/iso, media/img, media/.staging created; staging write/read/delete probe, flush and unmount completed. Storage initialization: PASS. Backup directory was present; backup hashes not rechecked in this test. Suggested fstab line printed locally only; no UUID published and no fstab edit yet.

## VM-06.3 — persistent optional mount (planned)

Use the local card's UUID and the previously proposed exFAT fstab options (rw,nofail,nosuid,nodev,noexec,uid=0,gid=0,fmask=0077,dmask=0077,x-systemd.device-timeout=5s,x-systemd.mount-timeout=15s 0 0). Verify identity and unmounted state again, reject existing source/target entries, save original fstab in a private local backup, validate a candidate with findmnt --verify --tab-file before replacing it, then daemon-reload and start only the generated mount unit. Verify exact source, mount options, root ownership and directories, and existing lab HTTP/gadget status. Do not mount all filesystems, restart KVM units or reboot at this step. If configuration fails, inspect errors and restore original fstab; never unmount a medium exported to a target. Optional boot behavior and missing/wrong/read-only mount guards remain pending. Existing lab ISO is still backed by eMMC; SD is not yet used by the gadget. Independent backup copy still unconfirmed. References: https://manpages.debian.org/trixie/util-linux/findmnt.8.en.html and https://www.freedesktop.org/software/systemd/man/latest/systemd.mount.html .

## VM-06.3 — optional fstab mount configured, 2026-12-15

Operator console confirms original fstab backed up locally, candidate validated with zero errors/warnings, installed and daemon-reloaded; generated mount unit active, exFAT RW on intended SD, root:root 0700 for mount and all media directories. Lab CD-ROM remains bound to eMMC image, UDC configured/high-speed, status ready=true, HW MJPEG 1920x1080 capture/queue/client 30 FPS, one client, zero failed units. Persistent mount configuration and immediate mount: PASS. Boot with/without card not yet tested. No raw UUID, backup path, or client identifiers published.

## VM-06.4 — Storage Manager first implementation

Added scripts/storage_manager.py (status, list, probe). Uses local fstab UUID and Linux mountinfo/fdinfo, checks mount root, exFAT, RW and security flags, UUID block-device major/minor and SD parent type, root-only directories and matching mount IDs. Opens directories with O_NOFOLLOW and retains directory FDs; no mkdir or write beneath an unmounted eMMC mountpoint. Inventory limited to regular root-owned named ISO/IMG files in the designated folders, excludes staging/backups. Probe exclusively creates a random temporary file inside staging, writes, fsyncs, reads and removes it; lock shared with init script, rejects unsafe lock paths. Outputs JSON, exit 2 on expected storage failure. This is a lab CLI, no production API or actual image import/delete yet; no gadget or fstab changes. Directory FD anchoring prevents falling back to eMMC if a mount disappears, but does not guarantee successful I/O after physical removal. File contents and ISO/IMG format validation during future import remain separate tasks.

Next: syntax check on X96, status/list/probe on mounted card; controlled unmount only while current lab LUN is still backed by eMMC and no SD users, confirm underlying mountpoint empty, require status/probe failure (exit 2), verify no entries created, remount via generated unit and repeat status. Keep current lab web/video running; never force or lazy unmount. Wrong UUID, read-only mount and cold boot tests remain pending. No tests of the new code executed yet at time of commit. Keep independent backup before large writes.

## VM-06.4 — storage manager acceptance, 2026-12-15

Operator console confirms clean fast-forward to d5b4eea, Python compilation, ready=true on the mounted SD, capacity 53734277120 bytes / free 37965791232 bytes, empty inventory, successful staging write/read/remove probe and empty staging afterward. With the laboratory LUN still backed by the eMMC ISO, the SD mount unit was stopped; status and probe both returned exit 2 with the expected dedicated-mountpoint error. The underlying eMMC directory remained empty. Remount restored ready=true; UDC remained configured/high-speed and HTTP status showed HW MJPEG 1920x1080 at 30 FPS, one client. Base inventory, write probe, orderly unmount fail-closed protection and remount: PASS. Physical card removal during I/O, wrong UUID, read-only mount and cold boot with/without card remain untested. No raw logs or identifiers published.

## VM-06.5 — guarded import of laboratory images (implementation)

Added import-test iso/img to storage_manager.py. Only the fixed root-owned 0400 eMMC laboratory files are accepted; verify fixed size/range and basic FAT16/ISO9660 signatures (not a full filesystem or boot validation). Open source read-only. Use existing storage validation and directory FD anchoring, shared exclusive lock, at least 128 MiB free-space reserve, bounded 1 MiB chunks, exclusive random staging file, SHA-256 of copied source bytes, size check, fsync and staged readback hash, check source stat unchanged. Publish via Linux renameat2 RENAME_NOREPLACE using directory FDs, no unsafe overwrite fallback or exFAT hard link; sync destination and staging directories. Upstream exFAT implementation accepts RENAME_NOREPLACE (https://linux.googlesource.com/linux/kernel/git/torvalds/linux/+/aaed66fadba2d2de8fe0daa0aa3eac827d2076b9/fs/exfat/namei.c). Actual target support remains to be tested. Ordinary pre-publication failure removes own staging file; a failure after successful rename or sudden power loss may leave a final or staging file, requiring inspection, not automatic deletion. No source deletion, no gadget/USB change, no backup access. Staged hash readback is not an independent power-cycle durability check. Lab CLI only; generic upload/delete/API not yet implemented.

Next: compile on X96, import ISO then IMG, independently compare source/destination sizes and hashes, list both images and ensure staging empty. Repeat an import and require exit 2 without modifying the existing file. Current eMMC-backed lab CD-ROM remains active. Keep originals. After successful import, implement guarded SD-backed lab attachment and host full-image hash test. Boot and /boot FAT check, off-device backup copy, large-file and physical removal scenarios still pending.

## VM-06.5 — guarded import verified, 2026-12-15

Operator console confirms fast-forward to e3448a0, Python compilation, successful fixed ISO and IMG imports with staged hash verification and publication. ISO 1425408 bytes, IMG 67108864 bytes. Independently compared source/destination sizes and SHA-256: both match; blkid identifies ISO9660 and FAT16 respectively. Inventory shows both files; staging empty. Duplicate ISO import returned exit 2 with destination-exists error, existing hash unchanged, staging still empty. Import/verification/no-overwrite: PASS on target. Available SD bytes 37897240576 after imports. Original eMMC copies retained; no raw hashes or identifiers published. Atomic publication on target demonstrated, but crash/power-loss durability not established.

## VM-06.6 — SD-backed laboratory LUN (implementation)

Added insert-sd action to virtual-media-lab.py. Select fixed ISO/IMG according to existing cdrom mode; require empty LUN and existing validated laboratory gadget. Acquire storage manager lock, validate mounted SD, open fixed file relative to verified directory FD with O_NOFOLLOW, check regular root-only file and mount ID, compare size and SHA-256 against original verified eMMC test image. Hold validated file and directory FDs through synchronous ConfigFS file write using /proc/<pid>/fd/<fd>, then require canonical backing path readback; kernel fsg_lun_open retains its own file reference and fsg_show_file reports resolved file path (https://github.com/torvalds/linux/blob/master/drivers/usb/gadget/function/storage_common.c). No fallback to another file if this fails. Eject now accepts either fixed SD or eMMC backing path; plain insert remains eMMC, insert-sd explicitly selects SD. No changes to UDC, mode, ro, normal services or fstab. Lab-only code, not yet compiled or exercised on X96. Ordinary unmount must not be attempted while SD image is exported; never force/lazy unmount or physically remove mounted card.

Next: in current optical mode, compile, unmount target filesystem/close files, eject existing eMMC ISO, insert-sd, confirm canonical SD path and unchanged HID/UDC, host size/full SHA-256/README and physical web controls. Eject and reinsert SD image once more; verify host identity and media read. If insertion fails, inspect status; if LUN is empty, plain insert restores original eMMC test image. Test IMG mode separately with controlled re-enumeration, not a live cdrom flag change. No deletion of originals. Cold boot, larger bootable ISO, generic imports and production service/API integration remain open.

## VM-06.6 — SD-backed ISO acceptance, 2026-12-15

Operator console confirms fast-forward to 003cfbf, compilation of both Python scripts, inventory of both SD test images, successful eject of eMMC ISO followed by insert-sd. ConfigFS readback shows the canonical SD ISO path, UDC configured/high-speed, all three HID mappings verified, removable=1, cdrom=1, ro=1. Target reports optical device, ISO9660, 2048-byte logical sectors, exact size 1425408 bytes and full SHA-256 matching original. Host USB topology retains the previous device identity with all four interfaces. Final HTTP status ready=true, active=false at sample time, HW MJPEG 1920x1080 capture/queue/client at 30 FPS, one client, SoC 46 C.

Operator separately submitted 12/12 PASS for SD-backed ISO acceptance: SD attachment, canonical path, CD-ROM enumeration, size/hash, README, keyboard, relative mouse, absolute mouse, video, eject, insert-sd and no USB re-enumeration. ISO SD attachment and dynamic media operations: PASS (console plus operator confirmation). Repeat SD cycle is operator-confirmed, not independently logged in the supplied console. No raw logs, hashes, private identifiers or screenshots published. IMG from SD remains pending; earlier IMG acceptance was from eMMC.

## VM-06.7 — SD-backed IMG acceptance (planned)

No code changes needed. Release browser HID, close files/unmount target ISO and eject using lab command; disconnect OTG, stop temporary web/video units, remove optical lab function, start existing disk-mode lab (initially eMMC IMG), reconnect target. Identify X96KVMTEST read-only removable USB disk by label and exact geometry rather than assuming /dev/sda. Restart only transient lab services and verify HTTP readiness. Unmount test filesystem and stop media I/O, eject eMMC IMG, insert-sd, confirm canonical SD IMG path with cdrom=0, ro=1, configured/high-speed UDC and unchanged HID mappings. Read entire target disk and compare exact size 67108864 bytes and SHA-256 with SD source; read README and test physical HID/video before/after another live eject/insert-sd. Record target bus/device identity before and after live changes; controlled re-enumeration when switching optical to disk mode is expected and is not part of the live-change test. Do not force eject or remove mounted SD. Once IMG passes, optionally test insert-sd rejection with empty LUN and orderly unmounted SD, then restore mount and verify insert-sd; keep lab services running. Production integration remains pending, with optional SD dependency and empty LUN at startup to be evaluated. Boot, offline /boot check and separate backup copy still open.

## VM-06.7 — SD-backed IMG acceptance, 2026-12-15

Operator console confirms controlled optical-to-disk rebind, new enumeration, transient service readiness, eMMC IMG eject, SD IMG insert with canonical backing path and repeated SD eject/insert. UDC configured/high-speed, all HID mappings verified, removable=1, cdrom=0, ro=1. Target sees removable read-only 64 MiB disk, 512-byte logical sectors, FAT16 label X96KVMTEST, three HID interfaces and one storage interface. Full direct host read 67108864 bytes in 2.21955 s (30.2 MB/s), matching SHA-256. Earlier eMMC result 30.0 MB/s in 2.24062 s. These are short end-to-end reads, potentially served from X96 page cache; not uncached SD performance or sustained benchmark. Final sampled video 1920x1080 at 30 FPS capture/queue/client, one client, 47 C. Operator submitted all 13 acceptance items PASS, including README read, keyboard, both mice, video, repeat dynamic operations and no re-enumeration during live media changes. SD-backed IMG acceptance: PASS. Main laboratory ISO and IMG mechanisms verified. No raw private logs or identifiers published.

## VM-07.1 — opt-in standard service / empty optical LUN (implementation)

Preserve default legacy start/stop and lab behavior. Add explicit --virtual-media to gadget-service.py and separate optional systemd drop-in (not installed by existing installer). Initial mode is removable read-only CD-ROM, empty at startup; no SD lookup or mount dependency. Validate original HID descriptors, exact fourth function/link and empty single LUN; attach MSC only when baseline UDC unbound, preserve already bound verified empty gadget without re-enumeration. Stop unbinds and removes only MSC, retains baseline HID for rollback. Stage 1 refuses unexpected nonempty backing file; no standard-service insert/eject/API yet. Do not use lab media commands while normal units are running. Existing lab lock serializes opt-in operations with lab script. Clean creation of baseline HID uses existing create routine. No kernel/DTB, standard unit files, video or web changes.

Test: close/unmount target IMG, release control, lab eject then disconnect OTG, stop transient services, lab stop. Confirm SD unmounted only after backing file released. Install optional drop-in explicitly (no overwrite), daemon-reload, verify effective ExecStart/ExecStop, start normal three units while SD unmounted. Reconnect target; verify empty CD-ROM plus all HID interfaces, web/video and physical control. Remount SD separately; verify no automatic media insertion. Test controlled standard stop/start and rollback via removing drop-in only after standard stop. Cold boot with/without physical card, missing storage insert, generic upload/delete, mode switching, bootable ISO, /boot check and independent backup copy remain open. New code not yet compiled or hardware tested. Reference: https://docs.kernel.org/usb/mass-storage.html (removable LUN permits empty backing file).
