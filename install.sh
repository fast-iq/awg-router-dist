#!/bin/sh
# One-shot installer for the RPi4 OpenWrt router (chat-paste friendly):
#   wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
# Installs awg-watchdog and hot-copies the updated LuCI AmneziaWG files
# (QR <= v30 + faster status). Backs up replaced files first.

set -e
D=https://raw.githubusercontent.com/fast-iq/awg-router-dist/main

echo "* backing up files we replace"
cp -a /www/luci-static/resources/protocol/amneziawg.js \
      /www/luci-static/resources/protocol/amneziawg.js.orig 2>/dev/null || true
cp -a /usr/share/rpcd/ucode/luci.amneziawg /tmp/luci.amneziawg.orig 2>/dev/null || true

echo "* awg-watchdog"
wget -qO /usr/bin/awg-watchdog        "$D/awg-watchdog"
wget -qO /etc/awg-watchdog.conf       "$D/awg-watchdog.conf"
wget -qO /etc/init.d/awg-watchdog     "$D/awg-watchdog-initd"
chmod +x /usr/bin/awg-watchdog /etc/init.d/awg-watchdog
/etc/init.d/awg-watchdog enable
/etc/init.d/awg-watchdog start

echo "* LuCI amneziawg (QR v30 + status speedup)"
wget -qO /www/luci-static/resources/protocol/amneziawg.js "$D/luci/amneziawg.js"
wget -qO /usr/share/rpcd/ucode/luci.amneziawg             "$D/luci/luci.amneziawg"

echo "* awg-report + LuCI watchdog page"
wget -qO /usr/bin/awg-report "$D/awg-report"
chmod +x /usr/bin/awg-report
wget -qO /usr/bin/awg-notify-file "$D/awg-notify-file"
chmod +x /usr/bin/awg-notify-file
mkdir -p /www/r /usr/share/luci/menu.d /usr/share/rpcd/acl.d \
         /usr/share/rpcd/ucode /www/luci-static/resources/view/status
cp -a /usr/share/rpcd/ucode/luci.awgwatchdog /tmp/luci.awgwatchdog.orig 2>/dev/null || true
wget -qO /usr/share/rpcd/ucode/luci.awgwatchdog                        "$D/luci/luci.awgwatchdog"
wget -qO /usr/share/luci/menu.d/luci-app-awg-watchdog.json             "$D/luci/menu.json"
wget -qO /usr/share/rpcd/acl.d/luci-app-awg-watchdog.json              "$D/luci/acl.json"
wget -qO /www/luci-static/resources/view/status/awgwatchdog.js         "$D/luci/awgwatchdog.js"

/etc/init.d/rpcd restart

# restarting rpcd (= ubus daemon) CAN leave netifd registrations stale
# (network.interface status then answers "Parsing message data failed").
# Only restart the network when that actually happened - no gratuitous blip.
if ! ubus call network.interface dump 2>/dev/null | grep -q '"interface"'; then
	echo "* control plane unresponsive -> restarting network (~10s blip)"
	/etc/init.d/network restart
fi

echo "* versions now on device:"
grep -m1 VERSION= /usr/bin/awg-watchdog; grep -m1 '^VERSION=' /usr/bin/awg-report
ls -l /www/luci-static/resources/protocol/amneziawg.js
echo "DONE. LuCI: Status -> AWG Watchdog (hard-refresh Ctrl+F5). Check: logread -e awg-watchdog | tail -5"
