#!/usr/bin/env bash
# Debian amd64 + systemd. No arguments = read-only preflight.
set -euo pipefail
umask 077
src=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
mode=${1:---preview}
case $mode in --preview|--check|--apply) ;; *) echo 'Usage: bash install-devbox.sh [--preview|--check|--apply]' >&2; exit 2;; esac
[[ $# -le 1 ]] || exit 2
url=https://deb.sagernet.org/files/ver_1LXYzy/sing-box_1.14.9_linux_amd64.deb
pkg_sha=8148ab03f5d053ad8305223f2248d2dc38d18e6205dcb5d06daf1daeb763b657
bin_sha=2e5c5c5084e301806508deca3c9b81b32f08a7d0f0b4f29f4a3e58fe83ba4eee
lib=/usr/local/lib/splitflow
cfg=/etc/splitflow/config.json
unit=/etc/systemd/system/splitflow.service
fail() { echo "ERROR: $*" >&2; exit 1; }
for c in python3 sudo dpkg dpkg-deb systemctl sha256sum ss curl install getent cmp stat; do
    command -v "$c" >/dev/null || fail "Missing: $c"
done
[[ $(dpkg --print-architecture) == amd64 && -d /run/systemd/system ]] || fail 'Requires amd64 and systemd'
[[ -f $src/splitflow.service && -f $src/devbox-config.py ]] || fail 'Missing service or configuration helper'
verify() { printf '%s  %s\n' "$1" "$2" | sha256sum -c -; }
check() {
    cmp -s "$src/splitflow.service" "$unit" || fail 'Service unit differs; refusing overwrite'
    verify "$bin_sha" "$lib/sing-box"
    [[ $(sudo -n stat -c '%U:%G:%a' "$cfg") == root:splitflow:640 ]] || fail 'Unexpected config permissions'
    sudo -n -u splitflow "$lib/sing-box" check -c "$cfg"
    systemctl is-enabled --quiet splitflow.service || fail 'Autostart disabled'
    systemctl is-active --quiet splitflow.service || fail 'Service inactive'
    [[ $(ss -H -ltn 'sport = :17890' | awk '{print $4}') == 127.0.0.1:17890 ]] || fail 'Unexpected bind address'
    code=$(curl -q -s --noproxy localhost --proxy http://127.0.0.1:17890 --max-time 5 -o /dev/null -w '%{http_connect}' https://accounts.google.com/ || true)
    [[ $code == 407 ]] || fail 'Anonymous CONNECT must return 407'
    echo 'PASS: binary, service, config permissions, loopback and authentication challenge'
}
if [[ $mode == --check ]]; then check; exit; fi
if [[ -f $unit && -f $lib/sing-box ]]; then
    echo 'Existing installation: no restart, key rotation or overwrite.'
    if [[ $mode == --apply ]]; then check; fi
    exit 0
fi
for target in "$lib" /etc/splitflow "$unit" "$unit.d" /etc/systemd/system/multi-user.target.wants/splitflow.service; do
    [[ ! -e $target && ! -L $target ]] || fail "Conflict: $target"
done
if getent passwd splitflow >/dev/null || getent group splitflow >/dev/null; then fail 'Existing splitflow account/group'; fi
[[ $(systemctl show splitflow.service -p LoadState --value) == not-found ]] || fail 'Unit already registered'
[[ -z $(ss -H -ltn 'sport = :17890') ]] || fail 'Port 17890 already in use'
echo 'Plan: install pinned sing-box 1.14.9, service account and loopback-only systemd unit.'
[[ $mode == --apply ]] || exit 0
[[ $EUID != 0 && -t 0 ]] || fail 'Run as ordinary user in an interactive terminal'
sudo -n true || fail 'Obtain normal sudo authorization first'
work=$(mktemp -d /tmp/splitflow-setup.XXXXXXXX)
created_user=0; created_lib=0; created_etc=0; created_unit=0; complete=0
cleanup() {
    set +e
    if (( !complete )); then
        if (( created_unit )); then
            sudo -n systemctl disable --now splitflow.service
            sudo -n rm -f -- "$unit"
            sudo -n systemctl daemon-reload
        fi
        if (( created_etc )); then sudo -n rm -f -- "$cfg"; sudo -n rmdir /etc/splitflow; fi
        if (( created_lib )); then sudo -n rm -f -- "$lib/sing-box"; sudo -n rmdir "$lib"; fi
        if (( created_user )); then sudo -n userdel splitflow; fi
    fi
    # Only this private, randomly created staging tree, never an installation path.
    [[ $work == /tmp/splitflow-setup.???????? && -O $work && ! -L $work ]] && rm -rf -- "$work"
}
trap cleanup EXIT
mkdir "$work/package" "$work/unpacked"
pkg="$work/package/sing-box.deb"
curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 180 -o "$pkg" "$url"
verify "$pkg_sha" "$pkg"
dpkg-deb -x "$pkg" "$work/unpacked"
binary="$work/unpacked/usr/bin/sing-box"
verify "$bin_sha" "$binary"
python3 -I "$src/devbox-config.py" "$work/config.json"
"$binary" check -c "$work/config.json"
sudo -n mkdir -m 0755 "$lib"; created_lib=1
sudo -n install -o root -g root -m 0755 "$binary" "$lib/sing-box"
verify "$bin_sha" "$lib/sing-box"
sudo -n useradd --system --no-create-home --user-group --home-dir /nonexistent --shell /usr/sbin/nologin splitflow; created_user=1
sudo -n mkdir -m 0750 /etc/splitflow; created_etc=1
sudo -n chgrp splitflow /etc/splitflow
sudo -n install -o root -g splitflow -m 0640 "$work/config.json" "$cfg"
sudo -n install -o root -g root -m 0644 "$src/splitflow.service" "$unit"; created_unit=1
sudo -n systemctl daemon-reload
sudo -n systemctl enable --now splitflow.service
for i in {1..40}; do
    if [[ -n $(ss -H -ltn 'sport = :17890') ]]; then break; fi
    sleep 0.25
done
check
complete=1
