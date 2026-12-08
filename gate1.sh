#!/bin/sh
# gate1.sh - one-shot diagnostics for the LuCI AWG Watchdog page.
# Run on the router:   wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/gate1.sh | sh
echo "== packages =="
apk info -e awg-watchdog luci-app-awg-watchdog 2>/dev/null
grep -m1 VERSION= /usr/bin/awg-report
grep -m1 GIT_REV= /usr/bin/awg-report

echo "== page JS markers (1 = feature present) =="
J=/www/luci-static/resources/view/status/awgwatchdog.js
for m in awg-download "settings card in DOM" "Watchdog settings"; do
	printf '  %-22s %s\n' "$m" "$(grep -c "$m" "$J" 2>/dev/null)"
done
ls -la "$J"

echo "== cgi endpoint =="
ls -la /www/cgi-bin/awg-download 2>/dev/null || echo "  CGI MISSING"

echo "== staging dir =="
ls -ld /www/r 2>/dev/null
ls -la /www/r 2>/dev/null | tail -3

echo "== rpcd module + method =="
grep -c set_config /usr/share/rpcd/ucode/luci.awgwatchdog 2>/dev/null
grep -m1 -o '"luci.awgwatchdog"' /usr/share/rpcd/acl.d/luci-app-awg-watchdog.json 2>/dev/null

echo "== live RPC roundtrip (root ubus, sets report_url to current value) =="
UBUS_URL=$(uci -q get awg-watchdog.main.report_url 2>/dev/null)
ubus call luci.awgwatchdog set_config "{\"report_url\":\"${UBUS_URL:-http://157.228.160.86:51821/notify/report}\"}"

echo "== conf after roundtrip =="
uci -q get awg-watchdog.main.report_url

echo
echo "Interpretation: every marker should be >=1, CGI present 755,"
echo "set_config print {\"ok\":true} and report_url update."
echo "If ubus says 'not found' - restart rpcd: /etc/init.d/rpcd restart"
