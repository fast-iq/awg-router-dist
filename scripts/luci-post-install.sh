#!/bin/sh
/etc/init.d/rpcd restart >/dev/null 2>&1 || true
exit 0
