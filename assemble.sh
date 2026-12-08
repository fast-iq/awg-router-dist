#!/bin/sh
# Assemble mkpkg file-trees from the repo sources (run before `owfeed build`).
set -e
cd "$(dirname "$0")"
rm -rf pkgroot

# awg-watchdog: service + report tools
A=pkgroot/awg-watchdog
mkdir -p $A/usr/bin $A/etc/init.d
cp awg-watchdog awg-report awg-notify-file $A/usr/bin/
STAMP=$(date -u +%Y-%m-%dT%H:%MZ)
REV=$(git rev-parse --short HEAD 2>/dev/null || echo local)
for f in awg-watchdog awg-report awg-notify-file; do
	sed -i "s/^BUILD_DATE=.*/BUILD_DATE=$STAMP/; s/^GIT_REV=.*/GIT_REV=$REV/" $A/usr/bin/$f
done

cp awg-watchdog.conf $A/etc/awg-watchdog.conf
cp awg-watchdog-initd $A/etc/init.d/awg-watchdog
chmod 755 $A/usr/bin/* $A/etc/init.d/*

# luci-app-awg-watchdog: status page (rpcd ucode module + view + menu + acl)
L=pkgroot/luci-app-awg-watchdog
mkdir -p $L/usr/share/rpcd/ucode $L/usr/share/rpcd/acl.d \
	$L/usr/share/luci/menu.d $L/www/luci-static/resources/view/status \
	$L/www/cgi-bin
cp luci/luci.awgwatchdog $L/usr/share/rpcd/ucode/luci.awgwatchdog
cp luci/acl.json $L/usr/share/rpcd/acl.d/luci-app-awg-watchdog.json
cp luci/menu.json $L/usr/share/luci/menu.d/luci-app-awg-watchdog.json
cp luci/awgwatchdog.js $L/www/luci-static/resources/view/status/awgwatchdog.js
cp luci/cgi-download $L/www/cgi-bin/awg-download
chmod 755 $L/www/cgi-bin/awg-download

# luci-proto-amneziawg: our fork's LuCI files (hot-copy twins are in luci/)
P=pkgroot/luci-proto-amneziawg
mkdir -p $P/www/luci-static/resources/protocol $P/usr/share/rpcd/ucode
cp luci/amneziawg.js $P/www/luci-static/resources/protocol/amneziawg.js
cp luci/luci.amneziawg $P/usr/share/rpcd/ucode/luci.amneziawg

echo "pkgroot assembled:"
find pkgroot -type f | sed 's/^/  /'