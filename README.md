# awg-router — AmneziaWG router toolkit for OpenWrt

Battle-tested pieces for running an **AmneziaWG client router** (RPi4 or similar)
that must survive bad cellular links and unattended reboots:

| Component | What it does |
|---|---|
| **awg-watchdog v4.0** | Every 10 s probes the tunnel (ICMP + HTTPS URL probe + TCP connect + WAN + modem signal). Latency ring history, staged recovery (tunnel restart → WAN restart → reboot), SAFE MODE after repeated boot failures, event queue that survives offline periods, daily digest (12:00 by default), automatic forensic report delivered to Telegram on incident. |
| **awg-report** | Packs logs, kernel ring, network state, WireGuard runtime, modem/USB history, watchdog history into one `tar.gz` (secrets redacted). |
| **awg-notify-file** | Uploads that `tar.gz` to your [awg-easy](https://github.com/fast-iq/awg-easy) panel, which forwards it to Telegram (`POST /notify/report`, awg-easy ≥ 15.2.3). Test the full chain: `sh /usr/bin/awg-notify-file manual-test`. |
| **LuCI page** (Status → AWG Watchdog) | History, live/bad samples, RTT chart (24 h), recovery buttons (restart tunnel / restart WAN / pause), and a settings form with auto-detected defaults you can override. |
| **luci-proto-amneziawg apk** | AmneziaWG interface type for LuCI (QR codes up to protocol v30), built for several OpenWrt releases. |

## Install (one line)

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
```

On **OpenWrt 25.12** this subscribes the router to our **signed apk feed**
(GitHub Pages, `apk` trust key) and installs `awg-watchdog`,
`luci-app-awg-watchdog`, `luci-proto-amneziawg` + Russian translations by
package name. From then on, **updates are native**:

```sh
apk update && apk upgrade     # or per-package: apk fix awg-watchdog
```

`/etc/awg-watchdog.conf` is a conffile — your edits survive upgrades. The key
and repo entries are kept across sysupgrade via `/lib/upgrade/keep.d/awg`.
On any other OpenWrt the installer automatically falls back to hot-copying
files from this repo (no feed needed). Re-run the one-liner any time.

Git enthusiasts instead:

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/git-mode.sh | sh
# updates later:   awg-update      (git pull + installer)
```

## Supported OpenWrt versions

Signed feed: **OpenWrt 25.12.x** (any patch version). Fallback hot-copy path:
any recent OpenWrt 2x with LuCI. The legacy unsigned .apk set (built per
release against the official SDK) stays downloadable in the rolling
[`apk-latest` release](https://github.com/fast-iq/awg-openwrt-luci/releases/tag/apk-latest);
new release lines are added to the feed by bumping `owfeed lock --update`.

## Configuration

Everything lives in `/etc/awg-watchdog.conf`:

- `TUNNEL_IF` / `WAN_IF` — interface names; leave empty to let the watchdog and
  the LuCI page auto-detect, or edit them on the LuCI page (Status → AWG
  Watchdog → *Watchdog settings*). Typed values always win over detected ones.
- `TUNNEL_TEST_IP` / `WAN_TEST_IP`, `CHECK_INTERVAL`, `BOOT_GRACE`, restart
  budgets, `DIGEST_HOUR` (default 12) — same form.
- Secrets stay file-only (never shown in the UI): `NOTIFY_CMD` and
  `REPORT_URL` + `REPORT_KEY`.

### Telegram report delivery (optional, recommended)

1. Deploy awg-easy ≥ **15.2.3** with a configured Telegram bot.
2. Open panel **Admin → General → Report upload key**, copy the key.
3. On the router, in `/etc/awg-watchdog.conf`:
   ```sh
   REPORT_URL="https://your-panel:51821/notify/report"   # or http:// if INSECURE
   REPORT_KEY="<the key from the panel>"
   ```
   Both variables can also be set from the LuCI page
   (Status → AWG Watchdog → settings: "Report upload URL" / "Report upload
   key"; an empty key field keeps the stored key, and the key is never
   displayed back in the browser).
   `apk add curl` is recommended (wget fallback exists). Now every tunnel/WAN
   incident posts the full forensic archive to Telegram by itself.

## Repo layout

- `awg-watchdog`, `awg-watchdog.conf`, `awg-watchdog-initd` — recovery service
  (source: fast-iq/awg-router repo, tests there)
- `awg-report`, `awg-notify-file` — forensic report + delivery
- `luci/` — hot-copies: `amneziawg.js` + `luci.amneziawg` (proto package
  files, source: fast-iq/amnezia-openwrt-luci) and the watchdog page
  (`awgwatchdog.js`, `luci.awgwatchdog`, `menu.json`, `acl.json`)

## Uninstall

```sh
/etc/init.d/awg-watchdog stop; /etc/init.d/awg-watchdog disable
rm -f /usr/bin/awg-watchdog /usr/bin/awg-report /usr/bin/awg-notify-file \
      /etc/awg-watchdog.conf /etc/init.d/awg-watchdog
rm -f /www/luci-static/resources/view/status/awgwatchdog.js \
      /usr/share/luci/menu.d/luci-app-awg-watchdog.json \
      /usr/share/rpcd/acl.d/luci-app-awg-watchdog.json \
      /usr/share/rpcd/ucode/luci.awgwatchdog
/etc/init.d/rpcd restart
```

Security note: packages are **unsigned** (`--allow-untrusted` is required) —
you are trusting this repository, review the scripts, they are all plain sh/JS.

---

The page header shows the exact installed package versions plus UTC build
date and git revision — so "did it actually update?" is answerable at a
glance (the installer prints the same).

LuCI page upgrades apply instantly: the package post-install clears LuCI's
/tmp JS/index caches (an old minified view module could otherwise shadow the
new one until an uhttpd restart).

Report collection is asynchronous: the button launches the collector in the
background (rpcd returns immediately, so LuCI never freezes), shows elapsed
seconds while it runs, then offers the archive when ready. Download reuses
OpenWrt's own backup mechanism: the file is served by a CGI
(`/www/cgi-bin/awg-download`) with a `Content-Disposition: attachment`
header, exactly like *System → Backup* — a navigation download no browser
blocks; a plain link points at the same CGI. The staged copy lives in
`/www/r` under a random token for one hour and the CGI only ever accepts
that exact name shape. Sections are
time-boxed and the whole run has a 110s budget; failures surface on the
button with the collector's last log lines instead of an endless spinner.

## Development gates (CI runs all of these)

`python3 scripts/feedtest.py [--pkgroot DIR] [--require-bump|--live]` — LuCI
menu.d/rpcd acl.d JSON schema (unknown action keys = broken route, exactly
the `/view/.js` 404 we hit), JS↔ACL↔ucode method cross-references, view JS
file existence, shell/JS/ucode syntax, conffile presence, per-package version
bump enforcement vs the published feed, and post-publish live verification.
Runtime harnesses: `tests/ucode_module.py` (rpcd module vs fixtures, needs
ucode), `tests/watchdog_shell.py` (full watchdog state machine B1–B6).
A push that breaks any gate never reaches the feed.

# awg-router — набор AmneziaWG для роутера на OpenWrt

Компоненты для роутера-**клиента AmneziaWG** (RPi4 и подобное), который должен
переживать плохие сотовые каналы и работу без человека:

- **awg-watchdog v4.0** — каждые 10 с проверяет туннель (ICMP + HTTPS-проба +
  TCP-соединение + WAN + уровень сигнала модема). Кольцевая история задержек,
  многоступенчатое восстановление (перезапуск туннеля → WAN → перезагрузка),
  SAFE MODE после серии сбойных загрузок, очередь событий, переживающая офлайн,
  ежедневный дайджест (по умолчанию в 12:00), при инциденте — форензик-отчёт
  сам летит в Telegram.
- **awg-report** — собирает логи, ядро, состояние сети, WireGuard-runtime,
  историю модема/USB и историю вотчдога в один `tar.gz` (секреты вырезаны).
- **awg-notify-file** — загружает архив на панель [awg-easy](https://github.com/fast-iq/awg-easy)
  (`POST /notify/report`, awg-easy ≥ 15.2.3), панель шлёт его в Telegram.
  Проверить всю цепочку на роутере: `sh /usr/bin/awg-notify-file manual-test`.
- **Страница LuCI** (Status → AWG Watchdog) — история, график RTT за сутки,
  кнопки восстановления (туннель / WAN / пауза) и форма настроек с
  автоопределением интерфейсов и возможностью переопределить вручную.
- **luci-proto-amneziawg apk** — тип интерфейса AmneziaWG для LuCI (QR до
  протокола v30), собирается для нескольких релизов OpenWrt.

## Установка (одна строка)

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
```

На **OpenWrt 25.12** роутер подписывается на нашу **подписанную apk-ленту**
(GitHub Pages, ключ доверия apk) и ставит `awg-watchdog`,
`luci-app-awg-watchdog`, `luci-proto-amneziawg` с русскими переводами по
именам пакетов. Дальше обновления — **штатными средствами**:

```sh
apk update && apk upgrade     # или точечно: apk fix awg-watchdog
```

`/etc/awg-watchdog.conf` — conffile: ваши правки при апгрейде сохраняются.
Ключ и адрес ленты переживают sysupgrade (`/lib/upgrade/keep.d/awg`).
На других версиях OpenWrt установщик сам откатывается на hot-copy файлов из
этого репозитория (лента не нужна). One-liner можно перезапускать.

Любителям git:

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/git-mode.sh | sh
# обновления потом просто:   awg-update
```

## Поддерживаемые версии OpenWrt

Подписанная лента: **OpenWrt 25.12.x** (любой патч). Запасной путь hot-copy:
любая свежая OpenWrt 2x с LuCI. Прежний набор неподписанных .apk (сборки под
каждый релиз на официальном SDK) остаётся в «плавающем» релизе
[`apk-latest`](https://github.com/fast-iq/amnezia-openwrt-luci/releases/tag/apk-latest);
новые ветки OpenWrt добавляются в ленту через `owfeed lock --update`.

## Настройка

Всё в `/etc/awg-watchdog.conf`: `TUNNEL_IF` / `WAN_IF` можно оставить пустыми —
интерфейсы определяются автоматически (proto `amneziawg` + дефолтный маршрут),
а на странице LuCI можно переопределить (вписанное вручную — приоритет).
Там же интервалы, бюджеты рестартов, час дайджеста и адрес/ключ загрузки
отчётов. `NOTIFY_CMD` остаётся только в файле; сам ключ отчётов никогда не
показывается обратно в браузер.

## Отчёт в Telegram (опционально, рекомендуется)

1. Панель awg-easy ≥ **15.2.3** с настроенным Telegram-ботом.
2. **Admin → General → Report upload key** — скопировать ключ.
3. В `/etc/awg-watchdog.conf` на роутере:
   ```sh
   REPORT_URL="https://ваша-панель:51821/notify/report"   # или http:// при INSECURE
   REPORT_KEY="<ключ из панели>"
   ```
   Обе переменные можно задать и со страницы LuCI (Status → AWG Watchdog →
настройки: «Report upload URL» / «Report upload key»; пустое поле ключа
сохраняет уже вписанный, и ключ никогда не показывается обратно в браузер).
Желательно `apk add curl` (есть и wget-ветка). После этого каждый инцидент
  сам присылает полный форензик-архив в Telegram.

Пакеты **не подписаны** (`--allow-untrusted` обязателен) — вы доверяете этому
репозиторию; все скрипты — простой sh/JS, проверяйте перед установкой.

В шапке страницы — точные версии установленных пакетов, UTC-дата сборки и
git-ревизия: «обновилось или нет» видно сразу (инсталлер печатает то же).

Обновления страницы LuCI применяются сразу: post-install пакета чистит
кеши JS/индекса в /tmp (старая минифицированная копия view-модуля могла
перекрывать новую до перезапуска uhttpd).

Сбор отчёта асинхронная: кнопка запускает коллектор в фоне (rpcd отвечает
сразу — LuCI не замерает), показывает секунды хода сборки и по готовности
предлагает архив: загрузка использует тот же механизм, что и бэкап настроек —
CGI `/www/cgi-bin/awg-download` отдаёт файл с заголовком
`Content-Disposition: attachment` (как *Система → Архив конфигурации*), и
ни один браузер такое не блокирует
роутера, этот путь не блокируется; обычная ссылка осталась как запасной
вариант. Секции ограничены по времени, общий бюджет — 110 с; ошибки
показываются на кнопке с последними строками лога коллектора, а не вечным
спиннером.

## Контроль качества (CI прогоняет всё)