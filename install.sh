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
/etc/init.d/rpcd restart

# restarting rpcd (= ubus daemon) can leave netifd registrations stale, which
# breaks "ubus call network.interface ... status" until netifd reconnects.
# Restart the network service so the control plane is coherent again.
echo "* restarting network (brief internet blip ~10s)"
/etc/init.d/network restart

echo "* versions now on device:"
ls -l /usr/bin/awg-watchdog /www/luci-static/resources/protocol/amneziawg.js
echo "DONE. Check: logread -e awg-watchdog | tail -5"
