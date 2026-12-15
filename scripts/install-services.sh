#!/bin/bash
# Install/remove unit files only. Start and enable are operator steps.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd -P)"
[[ $EUID == 0 && "$ROOT" == /opt/x96-kvm ]] || {
    echo "Run as root from /opt/x96-kvm" >&2; exit 1;
}
action=install
if (( $# )); then action="$1"; fi
case "$action" in
install)
    test -x "$ROOT/.venv/bin/python"
    command -v ustreamer >/dev/null
    /usr/bin/python3 -m py_compile "$ROOT/scripts/gadget-service.py"
    "$ROOT/.venv/bin/python" -m pip check
    for unit in x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service; do
        dst="/etc/systemd/system/$unit"
        if [[ -e "$dst" || -L "$dst" ]]; then
            cmp -s "$ROOT/systemd/$unit" "$dst" || {
                echo "Existing different unit: $dst; inspect before replacing" >&2; exit 1;
            }
        fi
    done
    systemd-analyze verify "$ROOT/systemd/x96-kvm-gadget.service" "$ROOT/systemd/x96-kvm-video.service" "$ROOT/systemd/x96-kvm-web.service"
    for unit in x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service; do
        install -m 0644 "$ROOT/systemd/$unit" "/etc/systemd/system/$unit"
    done
    systemctl daemon-reload
    echo "Installed. Stop manual processes, start units, enable only after test."
    ;;
remove)
    for unit in x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service; do
        dst="/etc/systemd/system/$unit"
        if [[ -e "$dst" || -L "$dst" ]]; then
            cmp -s "$ROOT/systemd/$unit" "$dst" || {
                echo "Existing different unit: $dst; refusing removal" >&2; exit 1;
            }
        fi
    done
    systemctl stop x96-kvm-web.service x96-kvm-video.service x96-kvm-gadget.service
    systemctl disable x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service
    for unit in x96-kvm-gadget.service x96-kvm-video.service x96-kvm-web.service; do
        rm -f "/etc/systemd/system/$unit"
    done
    systemctl daemon-reload
    echo "Units removed. Project, venv and unbound gadget retained."
    ;;
*) echo "Usage: $0 [install|remove]" >&2; exit 2 ;;
esac
