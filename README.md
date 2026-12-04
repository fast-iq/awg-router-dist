# awg-router-dist

Router-side distribution (files + packages) for the awg ecosystem.
Everything here is non-secret, hence public.

Router one-liner (watchdog + updated LuCI files, with backups):

    wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh

Layout:
- awg-watchdog, awg-watchdog.conf, awg-watchdog-initd - recovery service
  (source: fast-iq/awg-router repo, tests there)
- luci/amneziawg.js, luci/luci.amneziawg - hot-copy of our fork's LuCI package
  (source: fast-iq/amnezia-openwrt-luci, protocols/luci-proto-amneziawg 3.1.1-r2)
- apk/ - built .apk packages (when present):
    wget -O /tmp/l.apk https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/apk/luci-proto-amneziawg-3.1.1-r2_all.apk
    apk add --allow-untrusted --force-overwrite /tmp/l.apk
