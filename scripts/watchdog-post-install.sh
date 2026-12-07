#!/bin/sh
chmod 755 /etc/init.d/awg-watchdog /usr/bin/awg-watchdog /usr/bin/awg-report /usr/bin/awg-notify-file 2>/dev/null || true
if [ -x /etc/init.d/awg-watchdog ]; then
	/etc/init.d/awg-watchdog enable >/dev/null 2>&1 || true
	/etc/init.d/awg-watchdog restart >/dev/null 2>&1 || true
fi
exit 0
