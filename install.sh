#!/bin/sh
# Manual source installation on the target OPNsense firewall only.
set -eu
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
[ "$(uname -s)" = FreeBSD ] && [ -x /usr/local/sbin/opnsense-version ] || {
    echo 'This installer requires OPNsense.' >&2; exit 1;
}
if [ -x /usr/local/etc/rc.d/dhcpleasealert ]; then
    /usr/local/etc/rc.d/dhcpleasealert onestop || true
fi
find src -type f | while IFS= read -r source; do
    target="/usr/local/${source#src/}"
    install -d "$(dirname "$target")"
    case "$source" in
        src/etc/rc.d/*|src/etc/rc.syshook.d/*) mode=755 ;;
        *) mode=644 ;;
    esac
    install -m "$mode" "$source" "$target"
done
service configd restart
/usr/local/etc/rc.d/dhcpleasealert onestart
echo 'Installed. Open Services > DHCP Lease Alert (refresh the GUI if needed).'
