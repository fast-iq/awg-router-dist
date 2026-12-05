'use strict';
'require rpc';
'require view';
'require ui';

const callStatus = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'get_status',
	expect: {}
});

const callReport = rpc.declare({
	object: 'luci.awgwatchdog',
	method: 'run_report',
	timeout: 120000,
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

return view.extend({
	load: function() {
		return callStatus();
	},

	render: function(st) {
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

		const body = E([
			E('h2', _('AWG Watchdog')),
			E('p', badges),
			E('div', { 'class': 'section' }, [
				E('p', { 'class': 'section title' }),
				btn,
				E('p', { 'class': 'description' },
					_('Packs all logs, kernel ring, network state, wireguard runtime, modem/USB history and watchdog history into one tar.gz (secrets redacted). The file downloads straight to this browser.')),
			]),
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
