#!/bin/sh
if [ -x /etc/init.d/awg-watchdog ]; then
	/etc/init.d/awg-watchdog enable >/dev/null 2>&1 || true
	/etc/init.d/awg-watchdog restart >/dev/null 2>&1 || true
fi
exit 0
