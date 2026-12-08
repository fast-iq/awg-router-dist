#!/bin/sh
# luci-app-awg-watchdog post-install:
# 1. make rpcd pick up the new ucode module
/etc/init.d/rpcd restart >/dev/null 2>&1 || true
# 2. LuCI caches must go: an old cached view JS would keep serving the
#    previous page until an uhttpd restart otherwise.
# 3. un-break 403 downloads: /www/r may exist with restrictive (owner-only)
#    mode from an earlier install; www needs a+rx on the dir, a+r on files.
[ -d /www/r ] && chmod a+rx /www/r 2>/dev/null
find /www/r -name 'awg-report-*.tgz' -exec chmod a+r {} + 2>/dev/null
rm -rf /tmp/luci-modulecache /tmp/luci-indexcache /tmp/luci-sessioncache 2>/dev/null
exit 0
