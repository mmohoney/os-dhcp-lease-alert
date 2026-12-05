#!/bin/sh
set -eu
cd "$(dirname "$0")"
php -l src/www/services_dhcpleasealert.php
php -l src/etc/inc/plugins.inc.d/dhcpleasealert.inc
for script in install.sh uninstall.sh validate.sh +POST_INSTALL +PRE_DEINSTALL +POST_DEINSTALL \
    src/etc/rc.d/dhcpleasealert src/etc/rc.syshook.d/start/95-dhcpleasealert; do
    sh -n "./$script"
done
/usr/local/bin/python3 tools/check_structure.py
/usr/local/bin/python3 -m unittest discover -s tests -v
