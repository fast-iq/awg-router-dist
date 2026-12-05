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
	timeout: 120000,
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

	const pt = (i, v) => '%.1f,%.1f'.format(
		pad + i * (w - 2 * pad) / (n - 1),
		h - pad - Math.min(v, max) * (h - 2 * pad) / max);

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
			E('svg', { viewBox: '0 0 %d %d'.format(w, h), style: 'width:100%%;height:%dh;background:rgba(0,0,0,.08)' .format(h) },
				series(1, '#3b82f6').concat(series(2, '#10b981')))),
		legend
	]);
}

function runReport(btn) {
	btn.disabled = true;
	btn.firstChild.data = _('Collecting…');

	callReport().then((res) => {
		btn.disabled = false;
		btn.firstChild.data = _('Create & download report');

		if (!res || res.ok !== true) {
			ui.addNotification(null, E('p', _('Report failed: %s').format(
				res && res.error ? String(res.error).substring(0, 300) : '?')), 'error');
			return;
		}

		if (res.web) {
			/* same-origin download; token in name, pruned after 1 hour */
			const a = document.createElement('a');
			a.href = res.web;
			a.download = res.web.split('/').pop();
			document.body.appendChild(a);
			a.click();
			a.remove();
			ui.toast('info', _('Report ready: %s').format(res.archive), 5000);
		} else {
			ui.addNotification(null, E('p', _('Report created on device: %s').format(res.archive)));
		}
	}).catch((e) => {
		btn.disabled = false;
		btn.firstChild.data = _('Create & download report');
		ui.addNotification(null, E('p', _('Report failed: %s').format(e.message || e)), 'error');
	});
}

function actButton(label, cls, confirmText, fn, btn) {
	return E('button', {
		'class': 'cbi-button ' + cls,
		'style': 'margin-right:.5em',
		'click': ui.createHandlerFn(this, () => {
			const task = () => {
				btn.disabled = true;
				const keep = btn.firstChild.data;
				btn.firstChild.data = _('Working…');
				fn().then((res) => {
					btn.disabled = false;
					btn.firstChild.data = keep;
					if (res && res.ok === false)
						ui.addNotification(null, E('p', String(res.error || 'failed')), 'error');
					else
						ui.toast('info', label, 3000);
				}).catch((e) => {
					btn.disabled = false;
					btn.firstChild.data = keep;
					ui.addNotification(null, E('p', e.message || String(e)), 'error');
				});
			};
			if (confirmText)
				ui.confirm(confirmText, _('This briefly interrupts the connection.')).then(task);
			else
				task();
		})
	}, label);
}

return view.extend({
	load: function() {
		return Promise.all([callStatus(), callRtt()]);
	},

	render: function([st, rtt]) {
		st = st || {};

		const badges = [
			E('span', { 'class': 'badge', 'style': 'margin-right:.5em' },
			'v%s'.format(st.version || '?')),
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
			'click': ui.createHandlerFn(this, runReport),
		}, _('Create & download report'));

		const pauseBtn = E('button', {
			'class': 'cbi-button ' + (st.paused ? 'cbi-button-positive' : 'cbi-button-negative'),
			'style': 'margin-right:.5em',
			'click': ui.createHandlerFn(this, (el) => {
				el.disabled = true;
				callPause({ pause: !st.paused }).then((res) => {
					location.reload();
				}).catch((e) => {
					el.disabled = false;
					ui.addNotification(null, E('p', e.message || String(e)), 'error');
				});
			})
		}, st.paused ? _('Resume watchdog') : _('Pause watchdog'));

		const body = E([
			E('h2', _('AWG Watchdog')),
			E('p', badges),
			E('div', { 'class': 'section' }, [
				E('p', { 'class': 'section title' }),
				btn,
				pauseBtn,
				actButton.call(this, _('Restart tunnel'), 'cbi-button-action',
					_('Restart the AmneziaWG tunnel interface?'), callRestartTunnel,
					E('span')),
				actButton.call(this, _('Restart WAN'), 'cbi-button-action',
					_('Restart the uplink interface?'), callRestartWan,
					E('span')),
				E('p', { 'class': 'description' },
					_('Packs all logs, kernel ring, network state, wireguard runtime, modem/USB history and watchdog history into one tar.gz (secrets redacted). The file downloads straight to this browser.')),
			]),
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
