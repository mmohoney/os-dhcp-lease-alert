#!/bin/sh
set -eu
cd "$(dirname "$0")"
[ "$(id -u)" = 0 ] || { echo 'Run as root.' >&2; exit 1; }
[ "$(uname -s)" = FreeBSD ] && [ -x /usr/local/sbin/opnsense-version ] || {
    echo 'This uninstaller requires OPNsense.' >&2; exit 1;
}
/usr/local/etc/rc.d/dhcpleasealert onestop || true
# Only remove the exact files this plugin owns, never DHCP files or history.
for target in \
    /usr/local/etc/rc.d/dhcpleasealert \
    /usr/local/etc/inc/plugins.inc.d/dhcpleasealert.inc \
    /usr/local/etc/rc.syshook.d/start/95-dhcpleasealert \
    /usr/local/opnsense/service/conf/actions.d/actions_dhcpleasealert.conf \
    /usr/local/opnsense/mvc/app/models/OPNsense/DhcpLeaseAlert/Menu/Menu.xml \
    /usr/local/opnsense/mvc/app/models/OPNsense/DhcpLeaseAlert/ACL/ACL.xml \
    /usr/local/opnsense/scripts/dhcpleasealert/monitor.py \
    /usr/local/www/services_dhcpleasealert.php; do
    rm -f "$target"
done
service configd restart
echo 'Removed plugin files. Settings and /conf/dhcpleasealert device history retained.'
