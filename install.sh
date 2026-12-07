#!/bin/sh
# One-shot installer for OpenWrt routers running the AmneziaWG client (chat-paste friendly):
#   wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
# Tier 1 (OpenWrt 25.12.x): subscribe to the signed apk feed and `apk add` by name -
#   future updates are then just `apk update && apk upgrade`.
# Tier 2 (anything else / feed unreachable): hot-copy files from this repo and grab
#   the .apk built for (or below) this router's OpenWrt version.
# Neither tier restarts the network unless the LuCI control plane actually broke.

set -e
D=https://raw.githubusercontent.com/fast-iq/awg-router-dist/main
FEED=https://fast-iq.github.io/awg-router-dist

MODE=feed
if ! command -v apk >/dev/null 2>&1; then
	MODE=legacy
elif [ -r /etc/openwrt_release ]; then
	. /etc/openwrt_release
	LINE=$(echo "${DISTRIB_RELEASE:-}" | cut -d. -f1,2)
	[ "$LINE" = "25.12" ] || MODE=legacy
else
	MODE=legacy
fi

if [ "$MODE" = feed ]; then
	echo "* subscribing to the signed apk feed (OpenWrt 25.12)"
	apk add ca-bundle libustream-mbedtls >/dev/null 2>&1 || true
	if wget -qO /etc/apk/keys/awg.pem $FEED/awg.pem; then
		ARCH=$(cat /etc/apk/arch 2>/dev/null || echo unknown)
		echo "$FEED/releases/25.12/$ARCH/packages.adb" > /etc/apk/repositories.d/awg.list
		mkdir -p /lib/upgrade/keep.d
		printf '%s\n' /etc/apk/keys/awg.pem /etc/apk/repositories.d/awg.list > /lib/upgrade/keep.d/awg
		if apk update && apk add awg-watchdog luci-app-awg-watchdog luci-proto-amneziawg luci-i18n-amneziawg-ru; then
			echo "Installed package versions:"
			apk info -v awg-watchdog luci-app-awg-watchdog luci-proto-amneziawg 2>/dev/null
			grep -m2 'BUILD_DATE=\|GIT_REV=' /usr/bin/awg-watchdog
			echo "DONE via signed feed."
			echo "Future updates:  apk update && apk upgrade"
			echo "LuCI: Status -> AWG Watchdog (hard-refresh Ctrl+F5)."
			exit 0
		fi
	fi
	echo "* feed path failed, falling back to hot-copy install"
	MODE=legacy
fi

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

echo "* amneziawg LuCI proto package (picked for this router's OpenWrt)"
APKBASE=https://github.com/fast-iq/amnezia-openwrt-luci/releases/download/apk-latest
RW=""
[ -r /etc/os-release ] && RW=$(grep -m1 '^VERSION_ID=' /etc/os-release | cut -d'"' -f2)
case "$RW" in
	*[0-9]*) : ;;
	*) [ -r /etc/openwrt_release ] && RW=$(grep -m1 '^DISTRIB_RELEASE=' /etc/openwrt_release | cut -d'"' -f2) ;;
esac
echo "  router OpenWrt: ${RW:-unknown}"
FILES=$(wget -qO- "$APKBASE/FILES.txt" 2>/dev/null)
PICK=""
if [ -n "$FILES" ]; then
	PICK=$(echo "$FILES" | cut -d' ' -f1 | sort -uVr | while read -r v; do
		if [ "$(printf '%s\n%s\n' "$v" "$RW" | sort -V | head -1)" = "$v" ]; then
			echo "$v"
			break
		fi
	done | head -1)
fi
if [ -z "$FILES" ]; then
	echo "  WARN: cannot fetch FILES.txt - install the apk manually"
elif [ -z "$PICK" ]; then
	echo "  WARN: no package build for OpenWrt $RW (router older than our oldest build)"
else
	echo "  using packages built for OpenWrt $PICK"
	echo "$FILES" | grep "^$PICK " | cut -d' ' -f2 > /tmp/awg-apk-list
	while read -r f; do
		wget -qO "/tmp/$f" "$APKBASE/$f"
	done < /tmp/awg-apk-list
	apk add --allow-untrusted --force-overwrite \
		/tmp/luci-proto-amneziawg-*.apk /tmp/luci-i18n-amneziawg-*.apk /tmp/luci-lib-uqr-*.apk
	rm -f /tmp/luci-proto-amneziawg-*.apk /tmp/luci-i18n-amneziawg-*.apk /tmp/luci-lib-uqr-*.apk
fi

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
