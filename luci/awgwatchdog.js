'use strict';
'require rpc';
'require view';
'require ui';

const callStatus = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'get_status',
	expect: {}
});

const callRtt = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'get_rtt',
	expect: {}
});

const callReport = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'run_report',
	timeout: 20000,
	expect: {}
});

const callReportCheck = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'check_report',
	timeout: 15000,
	expect: {}
});

const callRestartTunnel = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'restart_tunnel',
	timeout: 60000,
	expect: {}
});

const callRestartWan = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'restart_wan',
	timeout: 90000,
	expect: {}
});

const callPause = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'set_pause',
	params: { pause: 'string' },
	expect: {}
});

const callGetConfig = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'get_config',
	expect: {}
});

const callSetConfig = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'set_config',
	params: {
		tunnel: 'string', wan: 'string', tunnel_ip: 'string',
		wan_ip: 'string', interval: 'string', grace: 'string',
		t_restarts: 'string', w_restarts: 'string',
		digest_hour: 'string', report_on_incident: 'string',
		report_url: 'string', report_key: 'string'
	},
	timeout: 30000,
	expect: {}
});

/* epoch-prefixed log lines -> human timestamps, newest at top */
function prettyLog(text) {
	if (text == null)
		return _('(not available)');
	if (text === '')
		return _('(empty)');

	return text.split('\n').reverse().map((line) => {
		const m = line.match(/^(\d{10}) (.*)$/);
		if (!m)
			return line;
		const d = new Date(+m[1] * 1000);
		return '%s — %s'.format(
			d.getFullYear() + '-' +
			String(d.getMonth() + 1).padStart(2, '0') + '-' +
			String(d.getDate()).padStart(2, '0') + ' ' +
			String(d.getHours()).padStart(2, '0') + ':' +
			String(d.getMinutes()).padStart(2, '0') + ':' +
			String(d.getSeconds()).padStart(2, '0'),
			m[2]);
	}).join('\n');
}

function section(title, text, hint) {
	const node = E('div', { 'class': 'section' }, [
		E('h4', title),
		E('pre', { 'style': 'white-space:pre-wrap;word-break:break-word;max-height:22em;overflow:auto' },
			hint ? hint + '\n' + prettyLog(text) : prettyLog(text))
	]);
	return node;
}

function bootLabel(state) {
	switch ((state || '').trim()) {
	case 'running': return _('currently running (clean)');
	case 'wdt-reboot': return _('previous exit: watchdog reboot');
	default: return state ? state.trim() : _('(unknown)');
	}
}

/* CSV ring (epoch,tunnel_rtt,wan_rtt,tcp_ms,signal) -> inline SVG sparkline
 * with one polyline per series; "n/a" samples break the line. */
function rttChart(csv) {
	if (!csv)
		return E('p', { 'class': 'description' }, _('no samples yet'));

	const rows = csv.split('\n').filter(l => l.indexOf(',') > 0).map(l => l.split(','));
	if (rows.length < 2)
		return E('p', { 'class': 'description' }, _('no samples yet'));

	const w = 800, h = 130, pad = 4;
	const n = rows.length;
	let max = 50;

	rows.forEach(r => {
		[1, 2].forEach(i => {
			const v = parseFloat(r[i]);
			if (!isNaN(v) && v > max)
				max = v;
		});
	});
	max = Math.min(max * 1.1, 60000);

	const pt = (i, v) => '%d,%d'.format(
		Math.round(pad + i * (w - 2 * pad) / (n - 1)),
		Math.round(h - pad - Math.min(v, max) * (h - 2 * pad) / max));

	const series = (col, color) => {
		let segs = [], cur = [];
		rows.forEach((r, i) => {
			const v = parseFloat(r[col]);
			if (isNaN(v)) {
				if (cur.length > 1)
					segs.push(cur.join(' '));
				cur = [];
			}
			else {
				cur.push(pt(i, v));
			}
		});
		if (cur.length > 1)
			segs.push(cur.join(' '));
		return segs.map(s => E('polyline', {
			points: s, fill: 'none', stroke: color, 'stroke-width': '1.5'
		}));
	};

	const last = rows[n - 1];
	const legend = E('p', { 'class': 'description', 'style': 'font-size:.85em' },
		'%s: %s ms   %s: %s ms   TCP: %s ms   signal: %s   (%d samples ≈ %d min)'
			.format(_('tunnel'), last[1], _('wan'), last[2], last[3], last[4] || 'n/a',
				n, n));

	return E('div', { 'class': 'section' }, [
		E('h4', _('Latency history (tunnel blue / wan green)')),
		E('div', { 'style': 'overflow-x:auto' },
			E('svg', { viewBox: '0 0 %d %d'.format(w, h), style: 'width:100%;height:' + h + 'px;background:rgba(0,0,0,.08)' },
				series(1, '#3b82f6').concat(series(2, '#10b981')))),
		legend
	]);
}

/* NOTE: ui.createHandlerFn() forwards the Event (or the view instance), NOT
 * the button node — node handlers must always close over the node instead. */
const REPORT_LABEL = _('Create & download report');

function setLabel(btn, text) {
	btn.textContent = text;
}

function runReport(btn) {
	btn.disabled = true;

	const base = _('Collecting');
	const restore = () => {
		btn.disabled = false;
		setLabel(btn, REPORT_LABEL);
	};
	const fail = (msg) => {
		restore();
		ui.addNotification(null, E('p', _('Report failed: %s').format(
			String(msg || '?').substring(0, 400))), 'error');
	};

	let secs = 0, idles = 0;

	const saveBlob = (r) => {
		let url = URL.createObjectURL(r.blob);
		let a = document.createElement('a');
		a.href = url;
		a.download = r.name;
		document.body.appendChild(a);
		a.click();
		a.remove();
		setTimeout(() => URL.revokeObjectURL(url), 30000);
	};

	const download = (st) => {
		restore();

		if (st.web) {
			/* st.web points at /www/cgi-bin/awg-download - the same
			 * Content-Disposition navigation mechanism OpenWrt's settings
			 * backup uses, which no browser download-blocker touches.
			 * We still fetch+Blob first (nicer filename + in-page error),
			 * and the plain CGI link in the notification is the fallback. */
			let dlBtn = E('button', { class: 'btn btn-primary btn-xs' },
				_('Download archive'));
			dlBtn.addEventListener('click', () => {
				dlBtn.disabled = true;
				setLabel(dlBtn, _('Preparing…'));
				fetch(st.web).then((resp) => {
					if (!resp.ok)
						throw new Error('HTTP ' + resp.status);
					return resp.blob().then((b) => ({
						blob: b,
						name: (st.web.split('f=')[1] || 'awg-report.tgz')
					}));
				}).then((r) => {
					try {
						saveBlob({ blob: r.blob, name: r.name });
					} catch (e) {
						dlBtn.disabled = false;
						setLabel(dlBtn, _('Download archive'));
						ui.addNotification(null, E('p', _('Download failed: %s').format(
							String(e))), 'error');
						return;
					}
					setLabel(dlBtn, _('Saved'));
					ui.addNotification(null, E('p', _('Archive saved: %s').format(
						r.name)), 'info', 8000);
				}).catch((e) => {
					dlBtn.disabled = false;
					setLabel(dlBtn, _('Download archive'));
					ui.addNotification(null, E('p', _('Download failed: %s').format(
						String(e))), 'error');
				});
			});
			ui.addNotification(null, E('p', [
				_('Report ready: '),
				dlBtn,
				E('br'),
				E('a', { href: st.web, download: st.web.split('/').pop() },
					_('direct link')),
				E('br'),
				E('small', st.archive)
			]), 'info', 120000);
		} else {
			ui.addNotification(null, E('p', _('Report created on device: %s').format(st.archive)));
		}
	};

	const poll = () => {
		setTimeout(() => {
			callReportCheck().then((st) => {
				secs += 5;
				setLabel(btn, '%s %d s'.format(base, secs));

				if (st && st.state === 'running') {
					if (secs > 240)
						fail(_('collector did not finish within 4 minutes'));
					else
						poll();
					return;
				}

				/* tiny window between launch and output-file creation */
				if (st && st.state === 'idle' && idles++ < 2) {
					poll();
					return;
				}

				if (st && st.state === 'done' && st.ok === true)
					download(st);
				else if (st && st.log)
					fail('%s: %s'.format(st.error || st.state, String(st.log).split('\n').slice(-3).join(' / ')));
				else
					fail((st && (st.error || st.state)) || '?');
			}).catch(fail);
		}, 5000);
	};

	setLabel(btn, base);
	callReport().then((res) => {
		if (res && (res.started === true || res.running === true))
			poll();
		else
			fail(res && res.error ? res.error : '?');
	}).catch(fail);
}

function makeActionButton(label, cls, confirmText, fn) {
	const btn = E('button', { 'class': 'cbi-button ' + cls, 'style': 'margin-right:.5em' }, label);

	btn.addEventListener('click', () => {
		const task = () => {
			btn.disabled = true;
			setLabel(btn, _('Working…'));
			fn().then((res) => {
				btn.disabled = false;
				setLabel(btn, label);
				if (res && res.ok === false)
					ui.addNotification(null, E('p', String(res.error || 'failed')), 'error');
				else
					ui.addNotification(null, E('p', label), 'info', 3000);
			}).catch((e) => {
				btn.disabled = false;
				setLabel(btn, label);
				ui.addNotification(null, E('p', e.message || String(e)), 'error');
			});
		};
		if (confirmText)
			ui.confirm(confirmText, _('This briefly interrupts the connection.')).then(task);
		else
			task();
	});

	return btn;
}

/* settings form: saved value wins, auto-detected candidate shown as placeholder */
function settingsCard(cfg) {
	cfg = cfg || { config: {}, detect: {} };
	const c = cfg.config || {}, d = cfg.detect || {};
	const fields = [
		['tunnel', _('Tunnel interface'), d.tunnels, _('netifd section of the AmneziaWG client')],
		['wan', _('WAN interface'), d.wans, _('carries the default route (device: %s)').format(d.wan_dev || '?')],
		['tunnel_ip', _('Tunnel test IP'), null, _('server end of the tunnel')],
		['wan_ip', _('WAN test IP'), null, _('probed bypassing the tunnel')],
		['interval', _('Check interval, s'), null, ''],
		['grace', _('Boot grace, s'), null, ''],
		['t_restarts', _('Tunnel restarts before blaming WAN'), null, ''],
		['w_restarts', _('WAN restarts before reboot'), null, ''],
		['digest_hour', _('Daily digest hour (0-23)'), null, _('router local time')],
		['report_on_incident', _('Self-report on incident (1/0)'), null, ''],
		['report_url', _('Report upload URL'), null, _('e.g. http://panel:51821/notify/report; empty = keep current')],
		['report_key', _('Report upload key'), null, _('from panel Admin \u2192 General; empty = keep current')]
	];

	const inputs = {};
	const rows = [];

	fields.forEach((f) => {
		const key = f[0], title = f[1], list = f[2], hint = f[3];
		const detected = (list && list.length) ? list[0] : null;
		let input;

		if (list && list.length) {
			const dl = 'awgwd-%s'.format(key);
			input = E('input', {
				'type': 'text', 'list': dl, 'id': 'awgwd-in-%s'.format(key),
				'class': 'cbi-input-text', 'value': c[key] || '',
				'placeholder': _('%s (detected)').format(detected)
			});
			rows.push(E('datalist', { 'id': dl }, list.map((v) => E('option', { 'value': v }))));
		} else {
			const isSecret = key === 'report_key';
			input = E('input', {
				'type': isSecret ? 'password' : 'text',
				'autocomplete': 'off',
				'id': 'awgwd-in-%s'.format(key),
				'class': 'cbi-input-text', 'value': isSecret ? '' : (c[key] || ''),
				'placeholder': isSecret
					? (c.report_key_set ? _('configured \u2014 empty keeps it') : _('not configured'))
					: (detected || '')
			});
		}

		inputs[key] = input;
		/* plain inline layout on purpose: cbi-value* classes only render
		 * predictably inside a full CBI map; in a bare view the theme may
		 * hide them (observed 12-08: card present in DOM, zero visible). */
		rows.push(E('div', { 'style': 'display:flex;gap:.6em;align-items:flex-start;margin:.35em 0' }, [
			E('label', { 'for': 'awgwd-in-%s'.format(key), 'style': 'flex:0 0 42%;padding-top:.3em' }, title),
			E('div', { 'style': 'flex:1;min-width:0' }, [
				input,
				hint ? E('div', { 'style': 'font-size:85%;color:#888' }, hint) : ''
			])
		]));
	});

	const saveBtn = E('button', { 'class': 'cbi-button cbi-button-save' }, _('Save & restart watchdog'));

	saveBtn.addEventListener('click', () => {
		const params = {};

		Object.keys(inputs).forEach((k) => {
			const v = inputs[k].value.trim();
			if (v !== '')
				params[k] = v;
		});

		console.log('[awg] save clicked, payload keys:',
			Object.keys(params).join(','), '(values withheld)');
		saveBtn.disabled = true;
		callSetConfig(params).then((res) => {
			console.log('[awg] set_config response:', JSON.stringify(res));
			saveBtn.disabled = false;
			if (!res || res.ok !== true)
				ui.addNotification(null, E('p', (res && res.error) || 'failed'), 'error');
			else
				ui.addNotification(null, E('p', _('Saved - watchdog restarted')), 'info', 4000);
		}).catch((e) => {
			console.log('[awg] set_config FAILED:', String(e));
			saveBtn.disabled = false;
			ui.addNotification(null, E('p', e.message || String(e)), 'error');
		});
	});

	const card = E('div', { 'class': 'section' }, [
		E('h4', _('Watchdog settings')),
		E('div', rows),
		E('p', [saveBtn]),
		E('p', { 'style': 'font-size:85%;color:#888' },
			_('Detected defaults are pre-filled as suggestions; typed values win. Empty fields keep their stored values; the report key is never shown back.'))
	]);

	/* NOTE: LuCI's E(tag, second) treats a bare Node second-arg as ATTRS,
 * not a child (E('p', node) yields an empty <p>) - children must be arrays. */
	/* visibility self-check (debug aid requested by user 12-08) */
	setTimeout(() => {
		console.log('[awg] settings card in DOM:', document.body.contains(card),
			'height:', card.offsetHeight, 'display:', getComputedStyle(card).display);
	}, 0);

	return card;
}

return view.extend({
	load: function() {
		return Promise.all([callStatus(), callRtt(), callGetConfig().catch(() => null)]);
	},

	render: function([st, rtt, cfg]) {
		st = st || {};

		const badges = [
			E('span', { 'class': 'badge', 'style': 'margin-right:.5em' },
			(st.wd_pkg ? String(st.wd_pkg).replace('awg-watchdog-', '')
				: 'v' + (st.version || '?')) + ' / ' +
			(st.ui_pkg ? String(st.ui_pkg).replace('luci-app-awg-watchdog-', '')
				: (st.app ? 'ui ' + st.app : '?')) +
			(st.build ? ' \u00b7 ' + st.build + (st.rev ? ' (' + st.rev + ')' : '') : '')),
			st.paused
				? E('span', { 'class': 'badge warning', 'style': 'margin-right:.5em' }, _('PAUSED'))
				: E('span', { 'class': 'badge success', 'style': 'margin-right:.5em' }, _('active')),
			E('span', { 'class': 'badge', 'title': _('last boot classification') },
				bootLabel(st.bootstate)),
		];

		if (st.uptime)
			badges.push(E('span', { 'class': 'badge', 'style': 'margin-left:.5em' },
				'%s %s'.format(_('uptime'), Math.floor(+st.uptime / 60) + ' min')));

		const btn = E('button', {
			'class': 'cbi-button cbi-button-action',
		}, REPORT_LABEL);
		btn.addEventListener('click', () => runReport(btn));

		const pauseBtn = E('button', {
			'class': 'cbi-button ' + (st.paused ? 'cbi-button-positive' : 'cbi-button-negative'),
			'style': 'margin-right:.5em',
		}, st.paused ? _('Resume watchdog') : _('Pause watchdog'));
		pauseBtn.addEventListener('click', () => {
			pauseBtn.disabled = true;
			setLabel(pauseBtn, _('Working…'));
			callPause({ pause: String(!st.paused) }).then((res) => {
				location.reload();
			}).catch((e) => {
				pauseBtn.disabled = false;
				setLabel(pauseBtn, st.paused ? _('Resume watchdog') : _('Pause watchdog'));
				ui.addNotification(null, E('p', e.message || String(e)), 'error');
			});
		});

		const body = E([
			E('h2', _('AWG Watchdog')),
			E('p', badges),
			E('div', { 'class': 'section' }, [
				E('p', { 'class': 'section title' }),
				btn,
				pauseBtn,
				makeActionButton(_('Restart tunnel'), 'cbi-button-action',
					_('Restart the AmneziaWG tunnel interface?'), callRestartTunnel),
				makeActionButton(_('Restart WAN'), 'cbi-button-action',
					_('Restart the uplink interface?'), callRestartWan),
				E('p', { 'class': 'description' },
					_('Packs all logs, kernel ring, network state, wireguard runtime, modem/USB history and watchdog history into one tar.gz (secrets redacted). The file downloads straight to this browser.')),
			]),
			settingsCard(cfg),
			rttChart(rtt && rtt.data),
			section(_('Live ring (current boot)'), st.ring),
			section(_('History (flash, survives reboot)'), st.laststate),
			section(_('Last incident before reboot'), st.incident,
				st.incident ? null : ''),
			section(_('Watchdog reboots'), st.reboots),
			section(_('Undelivered events queue'), st.events),
		]);

		return body;
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null,
});