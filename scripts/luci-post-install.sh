#!/bin/sh
# LuCI serves view JS through the dispatcher from a minified cache;
# without this an upgraded view module stays invisible until uhttpd restart
rm -rf /tmp/luci-modulecache /tmp/luci-indexcache /tmp/luci-sessioncache 2>/dev/null
/etc/init.d/rpcd restart >/dev/null 2>&1 || true
exit 0
