#!/usr/bin/env python3
"""Functional test for awg-watchdog: stub OpenWrt commands, drive failure
episodes across (simulated) reboots, assert escalation, safe mode, event
queue/notify, pause and boot forensics."""
import os, subprocess, time, shutil, stat, sys

BASE = '/tmp/awg-wd-test'
STUB = os.path.join(BASE, 'bin')
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
shutil.rmtree(BASE, ignore_errors=True)
os.makedirs(STUB)

def path(p): return os.path.join(BASE, p)
def writef(p, v): open(path(p), 'w').write(v)
def readf(p):
    try: return open(path(p)).read()
    except FileNotFoundError: return ''

for name, val in (('tunnel', '1'), ('wan', '1'),
                  ('tun_ping', '1'), ('url_ok', '0'), ('tcp_ok', '0'),
                  ('tunnel_dev', 'awg0'), ('wan_dev', 'wwan0')):
    writef(name, val)

def stub(fname, body):
    p = os.path.join(STUB, fname)
    open(p, 'w').write('#!/bin/sh\n' + body)
    os.chmod(p, os.stat(p).st_mode | stat.S_IEXEC)

stub('ubus', '''
IFACE=$3
STATE=%s/ubus-calls.log
case "$1 $2" in
  "call network.interface")
    if [ "$3" = "dump" ]; then echo '{"interface":{"awg1":{"up":true},"wwan":{"up":true}}}'; exit 0; fi
    case "$4" in
      status)
        if [ "$IFACE" = "awg" ]; then D=$(cat %s/tunnel_dev); else D=$(cat %s/wan_dev); fi
        [ "$D" = "none" ] && echo '{"up":false}' || echo "{\\"up\\":true,\\"l3_device\\":\\"$D\\",\\"route\\":[{\\"nexthop\\":\\"10.64.64.1\\"}]}"
        ;;
      *) echo "$IFACE $4" >> "$STATE" ;;
    esac ;;
esac
exit 0
''' % (BASE, BASE, BASE))

stub('jsonfilter', '''
IN=$(cat)
AWG_JF_IN="$IN" python3 -c "
import os, json, sys
q = sys.argv[1]
try: obj = json.loads(os.environ.get('AWG_JF_IN') or '{}')
except Exception: sys.exit(1)
if q == '@.l3_device': v = obj.get('l3_device')
elif q == '@.route[0].nexthop': v = (obj.get('route') or [{}])[0].get('nexthop')
else: v = None
if v is None: sys.exit(1)
print(v)
" "${2:-}" 2>/dev/null
''')

stub('ip', '''
case "$1 $2 $3" in
  "route show default") [ "$(cat %s/wan)" = 1 ] && echo "default via 10.64.64.1 dev wwan0 proto static" ;;
esac
if [ "$1" = link ] && [ "$2" = show ]; then
  [ "$(cat %s/tunnel)" = 1 ] || exit 1
fi
exit 0
''' % (BASE, BASE))

stub('ping', '''
DEV=""
PREV=""
for a in "$@"; do [ "$PREV" = "-I" ] && DEV=$a; PREV=$a; done
if [ "$DEV" = "awg" ]; then F=$(cat %s/tun_ping)
elif [ "$DEV" = "wwan0" ]; then F=$(cat %s/wan)
else F=0; fi
[ "$F" = 1 ] && exit 0 || exit 1
''' % (BASE, BASE))

stub('wget', '[ "$(cat %s/url_ok)" = 1 ] && exit 0 || exit 1' % BASE)
stub('nc', '[ "$(cat %s/tcp_ok)" = 1 ] && exit 0 || exit 1' % BASE)
stub('awg-notify-file', 'echo "report: $1" >> %s/report.log' % BASE)

stub('logger', 'echo "syslog: $*" >> %s/syslog.log' % BASE)
stub('awg', 'echo 1700000123')
stub('reboot', 'echo REBOOTED >> %s/actions.log' % BASE)

src = open(os.path.join(REPO, 'awg-watchdog')).read()
src = src.replace('sleep "$BOOT_GRACE"', 'sleep 0') \
         .replace('sleep 30', 'sleep 0').replace('sleep 2', 'sleep 0') \
         .replace('sleep 1', 'sleep 0').replace('sleep "$CHECK_INTERVAL"', 'sleep 0.2')
test_script = path('watchdog.test')
open(test_script, 'w').write(src)

env = dict(os.environ, PATH=STUB + ':/usr/bin:/bin',
           CHECK_INTERVAL='1', BOOT_GRACE='0',
           TUNNEL_RESTARTS_BEFORE_WAN='2', WAN_RESTARTS_BEFORE_REBOOT='5',
           REBOOT_LOOP_LIMIT='2', REBOOT_LOOP_WINDOW='86400',
           STATEDIR=BASE,
           RTTFILE=path('rtt.ring'),
           LASTREPORT=path('report.marker'),
           LASTDIGEST=path('digest.marker'),
           SIGNAL_CMD='echo csq=19',
           DIGEST_HOUR=os.popen('date +%H').read().strip(),
           REPORT_ON_INCIDENT='1', REPORT_THROTTLE='1800',
           NOTIFY_FILE=os.path.join(STUB, 'awg-notify-file'),
           NOTIFY_CMD='[ -f %s/notify-ok ] && echo "notify: $AWG_EVENT" >> %s/notify.log' % (BASE, BASE),
           CONF=path('nonexistent'))

proc = None
def boot():
    global proc
    if proc: proc.kill()
    proc = subprocess.Popen(['/bin/sh', test_script], env=env,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def setscen(**kw):
    for k, v in kw.items(): writef(k, str(v))

def alllogs():
    return readf('syslog.log') + readf('actions.log') + readf('notify.log')

def wait_count(pattern, n, timeout=15):
    deadline = time.time() + timeout
    while time.time() < deadline:
        if alllogs().count(pattern) >= n:
            return True
        time.sleep(0.1)
    return False

fails = []
def expect(name, ok):
    print(('PASS ' if ok else 'FAIL ') + name)
    if not ok: fails.append(name)

try:
    # ---- boot 1: healthy -> tunnel episode -> wan episode -> reboot ----
    boot()
    rtt0 = ''
    for _ in range(40):            # CI runners are slow: poll up to 20s
        rtt0 = readf('rtt.ring')
        if rtt0.count(',') >= 4 and 'csq=19' in rtt0:
            break
        time.sleep(0.5)
    expect('B1 rtt ring sampled (5 fields + signal)',
           rtt0.count(',') >= 4 and 'csq=19' in rtt0)
    expect('B1 daily digest fired (hour match, queued)',
           'daily digest' in readf('awg-watchdog.events'))
    setscen(tunnel=0, tun_ping=0)
    expect('B1 tunnel restart', wait_count('restarting netifd interface awg', 1))
    expect('B1 report dispatched on incident',
           wait_count('report: tunnel-dead', 1) or 'report: tunnel-dead' in readf('report.log'))
    expect('B1 escalation to wan restart', wait_count('escalating to wan restart', 1))
    setscen(wan=0)
    expect('B1 wan restart', wait_count('wan dead -> restarting wan iface', 1))
    expect('B1 reboot', wait_count('REBOOTED', 1))
    proc.wait(timeout=5)
    expect('B1 bootmark=wdt-reboot', readf('awg-watchdog.bootstate').strip() == 'wdt-reboot')
    expect('B1 reboot logged with timestamp', len(readf('awg-watchdog.reboots').split()) >= 1)
    expect('B1 report throttled on further states',
           readf('report.log').count('report:') == 1)
    expect('B1 events queued durably', 'wan-dead' in readf('awg-watchdog.events'))
    expect('B1 notify failure logged', 'notify delivery FAILED' in alllogs())
    expect('B1 events kept on failed delivery', 'wan-dead' in readf('awg-watchdog.events'))
    expect('B1 state mirrored to flash', 'STATE wan-dead' in readf('awg-watchdog.laststate'))
    expect('B1 incident log saved', 'wan dead' in readf('awg-watchdog.lastincident'))

    # ---- boot 2: forensics + queue flush; second episode -> reboot #2 ----
    writef('notify-ok', '1')   # delivery channel becomes healthy
    boot()
    expect('B2 classified watchdog reboot',
           wait_count('previous exit was a watchdog-initiated reboot', 1))
    expect('B2 queued events flushed to notify', wait_count('notify:', 1) and
           wait_count('flushing', 1))
    expect('B2 queue cleared', 'wan-dead' not in readf('awg-watchdog.events'))
    expect('B2 reboot #2', wait_count('REBOOTED', 2, timeout=20))
    proc.wait(timeout=5)

    # ---- boot 3: safe mode (2 reboots in window), suppression, pause ----
    boot()
    expect('B3 SAFE MODE engaged', wait_count('SAFE MODE', 1))
    expect('B3 reboot suppressed (still 2 total)',
           wait_count('reboot suppressed', 1, timeout=20) and
           alllogs().count('REBOOTED') == 2)
    # pause: no netifd ops while /tmp/awg-watchdog.pause exists
    pause = '/tmp/awg-watchdog.pause'
    open(pause, 'w').write('')
    time.sleep(0.6)   # let the in-flight iteration drain past the pause check
    n_restart_pat = alllogs().count('restarting netifd interface wwan')
    n0 = len(readf('ubus-calls.log'))
    time.sleep(1.5)
    expect('B3 pause suppresses actions', len(readf('ubus-calls.log')) == n0)
    os.remove(pause)
    n_pat = n_restart_pat
    expect('B3 resumes after unpause',
           wait_count('restarting netifd interface wwan', n_pat + 1, timeout=10))

    # ---- boot 4: unclean kill -> UNEXPECTED RESET ----
    proc.kill(); time.sleep(0.3)
    boot()
    expect('B4 UNEXPECTED RESET detected', wait_count('UNEXPECTED RESET', 1))

    # ---- boot 5: ICMP blocked but tunnel link up + URL probe ok -> healthy ----
    proc.kill(); time.sleep(0.3)
    open(path('syslog.log'), 'w').write('')
    setscen(tunnel=1, tun_ping=0, url_ok=1)
    boot()
    time.sleep(2.0)
    expect('B5 url-probe fallback keeps tunnel healthy',
           'STATE tunnel-dead' not in readf('syslog.log'))

    # ---- boot 6: ICMP blocked and URL probe fails -> tunnel-dead declared ----
    proc.kill(); time.sleep(0.3)
    setscen(wan=1, url_ok=0)
    boot()
    expect('B6 tunnel-dead when both probes fail',
           wait_count('STATE tunnel-dead', 1, timeout=10) or
           'STATE tunnel-dead' in readf('syslog.log'))
finally:
    if proc: proc.kill()

print('\n--- notify.log ---')
print(readf('notify.log')[:800])
sys.exit(1 if fails else 0)
