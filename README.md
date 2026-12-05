# awg-router — AmneziaWG router toolkit for OpenWrt

Battle-tested pieces for running an **AmneziaWG client router** (RPi4 or similar)
that must survive bad cellular links and unattended reboots:

| Component | What it does |
|---|---|
| **awg-watchdog v4.0** | Every 10 s probes the tunnel (ICMP + HTTPS URL probe + TCP connect + WAN + modem signal). Latency ring history, staged recovery (tunnel restart → WAN restart → reboot), SAFE MODE after repeated boot failures, event queue that survives offline periods, daily digest (12:00 by default), automatic forensic report delivered to Telegram on incident. |
| **awg-report** | Packs logs, kernel ring, network state, WireGuard runtime, modem/USB history, watchdog history into one `tar.gz` (secrets redacted). |
| **awg-notify-file** | Uploads that `tar.gz` to your [awg-easy](https://github.com/fast-iq/awg-easy) panel, which forwards it to Telegram (`POST /notify/report`, awg-easy ≥ 15.2.3). |
| **LuCI page** (Status → AWG Watchdog) | History, live/bad samples, RTT chart (24 h), recovery buttons (restart tunnel / restart WAN / pause), and a settings form with auto-detected defaults you can override. |
| **luci-proto-amneziawg apk** | AmneziaWG interface type for LuCI (QR codes up to protocol v30), built for several OpenWrt releases. |

## Install (one line)

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
```

Safe to re-run — it updates everything in place and does **not** restart the
network unless the LuCI control plane actually broke. Re-run it after every
release to update.

## Supported OpenWrt versions

The `.apk` packages are built by CI against the official SDK for each release
listed in the rolling
[`apk-latest` release](https://github.com/fast-iq/amnezia-openwrt-luci/releases/tag/apk-latest)
(currently **25.12.5 / 25.12.6**). `install.sh` reads your router's version and
picks the **newest build not newer than your router** — so it works on the
listed release *and any newer OpenWrt*, and refuses to install packages built
for a *newer* OpenWrt than you run. Older routers: wait for a build matching
your release or add it via the workflow's `versions` input.

The LuCI files are plain hot-copies (ucode + JS), they work on any recent
OpenWrt 2x with LuCI.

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
- **Страница LuCI** (Status → AWG Watchdog) — история, график RTT за сутки,
  кнопки восстановления (туннель / WAN / пауза) и форма настроек с
  автоопределением интерфейсов и возможностью переопределить вручную.
- **luci-proto-amneziawg apk** — тип интерфейса AmneziaWG для LuCI (QR до
  протокола v30), собирается для нескольких релизов OpenWrt.

## Установка (одна строка)

```sh
wget -qO- https://raw.githubusercontent.com/fast-iq/awg-router-dist/main/install.sh | sh
```

Повторный запуск безопасен: обновляет всё на месте и **не** перезапускает сеть,
если контрольный план LuCI жив. После каждого релиза — просто перезапустите
установщик.

## Поддерживаемые версии OpenWrt

`.apk` собираются CI на официальном SDK для релизов из «плавающего»
[релиза `apk-latest`](https://github.com/fast-iq/amnezia-openwrt-luci/releases/tag/apk-latest)
(сейчас **25.12.5 / 25.12.6**). `install.sh` определяет версию роутера и берёт
**самую свежую сборку не новее вашей** — то есть работает на указанном релизе
*и любой более новой OpenWrt*, а на *более старую* роутер-версию ставить
откажется. Файлы LuCI — обычные hot-copy (ucode + JS), работают на любой
свежей OpenWrt 2x с LuCI.

## Настройка

Всё в `/etc/awg-watchdog.conf`: `TUNNEL_IF` / `WAN_IF` можно оставить пустыми —
интерфейсы определяются автоматически (proto `amneziawg` + дефолтный маршрут),
а на странице LuCI можно переопределить (вписанное вручную — приоритет).
Там же интервалы, бюджеты рестартов, час дайджеста. Секреты (`NOTIFY_CMD`,
`REPORT_URL`, `REPORT_KEY`) — только в файле, в UI не показываются.

## Отчёт в Telegram (опционально, рекомендуется)

1. Панель awg-easy ≥ **15.2.3** с настроенным Telegram-ботом.
2. **Admin → General → Report upload key** — скопировать ключ.
3. В `/etc/awg-watchdog.conf` на роутере:
   ```sh
   REPORT_URL="https://ваша-панель:51821/notify/report"   # или http:// при INSECURE
   REPORT_KEY="<ключ из панели>"
   ```
   Желательно `apk add curl` (есть и wget-ветка). После этого каждый инцидент
  сам присылает полный форензик-архив в Telegram.

Пакеты **не подписаны** (`--allow-untrusted` обязателен) — вы доверяете этому
репозиторию; все скрипты — простой sh/JS, проверяйте перед установкой.
