/* VERS emergency sound: distinct cues per hazard, a repeating SOS alarm until
   someone silences it, spoken alerts made on the Pi (espeak-ng, works offline),
   and the speaker volume control on the station's own screen.
   Loaded after app.js; replaces its speak / playAlertTone / testVoice. */
(function () {
    'use strict';
    const html = document.documentElement;
    const KIOSK = html.classList.contains('kiosk');
    let soundOn = localStorage.getItem('vers_sound') !== 'off';

    // ---------- Web Audio ----------
    let ctx = null, master = null;
    function ac() {
        if (!ctx) {
            const C = window.AudioContext || window.webkitAudioContext;
            if (!C) return null;
            ctx = new C();
            const comp = ctx.createDynamicsCompressor();
            master = ctx.createGain();
            master.gain.value = 0.8;
            master.connect(comp);
            comp.connect(ctx.destination);
        }
        if (ctx.state === 'suspended') ctx.resume().catch(() => {});
        return ctx;
    }
    // Browsers other than the kiosk only allow sound after the first tap.
    ['pointerdown', 'keydown'].forEach(ev => window.addEventListener(ev, () => ac(), { capture: true, passive: true }));

    function tone(t0, freq, dur, o) {
        o = o || {};
        const osc = ctx.createOscillator(), g = ctx.createGain();
        osc.type = o.type || 'sine';
        osc.frequency.setValueAtTime(freq, t0);
        if (o.to) osc.frequency.linearRampToValueAtTime(o.to, t0 + dur);
        const peak = o.gain == null ? 0.45 : o.gain;
        g.gain.setValueAtTime(0.0001, t0);
        g.gain.exponentialRampToValueAtTime(peak, t0 + 0.012);
        g.gain.setValueAtTime(peak, t0 + Math.max(0.013, dur - 0.04));
        g.gain.exponentialRampToValueAtTime(0.0001, t0 + dur);
        osc.connect(g); g.connect(master);
        osc.start(t0); osc.stop(t0 + dur + 0.02);
    }

    // name: [length in seconds, builder]
    const CUES = {
        sos:      [2.0, t => { for (let i = 0; i < 4; i++) { tone(t + i * 0.5, 960, 0.24, { type: 'square', gain: 0.22 }); tone(t + i * 0.5 + 0.25, 720, 0.24, { type: 'square', gain: 0.22 }); } }],
        critical: [0.8, t => [0, 0.18, 0.36].forEach((d, i) => tone(t + d, 660 + i * 220, 0.15, { type: 'sawtooth', gain: 0.25 }))],
        fire:     [0.8, t => [0, 0.15, 0.3, 0.45, 0.6].forEach(d => tone(t + d, 1046, 0.1, { type: 'square', gain: 0.2 }))],
        flood:    [1.4, t => { tone(t, 420, 0.6, { to: 180 }); tone(t + 0.7, 420, 0.6, { to: 180 }); }],
        gas:      [1.2, t => { for (let i = 0; i < 3; i++) tone(t + i * 0.4, 520, 0.3, { type: 'triangle', to: 440 }); }],
        quake:    [1.5, t => { for (let i = 0; i < 6; i++) tone(t + i * 0.25, 110, 0.18, { type: 'sawtooth', gain: 0.4 }); }],
        presence: [0.4, t => { tone(t, 600, 0.08); tone(t + 0.14, 600, 0.08); }],
        fault:    [0.6, t => { tone(t, 330, 0.2, { type: 'triangle' }); tone(t + 0.28, 330, 0.2, { type: 'triangle' }); }],
        warning:  [1.3, t => { tone(t, 784, 0.45, { type: 'triangle' }); tone(t + 0.5, 523, 0.7, { type: 'triangle' }); }],
        report:   [0.6, t => { tone(t, 988, 0.18, { gain: 0.35 }); tone(t + 0.16, 1319, 0.35, { gain: 0.3 }); }],
        clear:    [0.9, t => [523, 659, 784, 1047].forEach((f, i) => tone(t + i * 0.14, f, 0.3, { gain: 0.3 }))],
        tick:     [0.15, t => tone(t, 880, 0.09, { gain: 0.3 })]
    };
    let busyUntil = 0;
    function cue(name, force) {
        if ((!soundOn && !force) || !CUES[name]) return;
        const c = ac();
        if (!c) return;
        const t = Math.max(c.currentTime + 0.03, busyUntil);
        CUES[name][1](t);
        busyUntil = t + CUES[name][0];
    }

    // ---------- Spoken alerts ----------
    const queue = [], recent = new Map();
    let speaking = false;
    function forSpeech(text) {
        return String(text || '')
            .replace(/Location\s+[-\d.]+\s*,\s*[-\d.]+\.?/gi, '')   // coordinates are for the screen, not the ear
            .replace(/-?\d+\.\d{3,}/g, '')
            .replace(/[_]+/g, ' ')
            .replace(/\bSOS\b/gi, 'S O S')
            .replace(/\s+/g, ' ').trim();
    }
    function say(text, opts) {
        opts = opts || {};
        if (!soundOn) return;
        const clean = forSpeech(text);
        if (!clean) return;
        const key = opts.key || clean, now = Date.now();
        if (recent.has(key) && now - recent.get(key) < (opts.dedupeMs == null ? 45000 : opts.dedupeMs)) return;
        recent.set(key, now);
        queue.push(clean);
        if (queue.length > 4) queue.splice(0, queue.length - 4);
        pump();
    }
    async function pump() {
        if (speaking || !queue.length) return;
        speaking = true;
        const text = queue.shift();
        try { await piSpeech(text); } catch (e) { await browserSpeech(text); }
        speaking = false;
        setTimeout(pump, 300);
    }
    async function piSpeech(text) {
        const c = ac();
        if (!c) throw new Error('no audio');
        const r = await fetch('/api/tts?text=' + encodeURIComponent(text));
        if (!r.ok) throw new Error('tts ' + r.status);
        const buf = await c.decodeAudioData(await r.arrayBuffer());
        const wait = Math.max(0, busyUntil - c.currentTime) + 0.1;
        return new Promise(res => {
            const src = c.createBufferSource(), g = c.createGain();
            g.gain.value = 1.3;
            src.buffer = buf; src.connect(g); g.connect(master);
            src.onended = res;
            src.start(c.currentTime + wait);
            setTimeout(res, (buf.duration + wait) * 1000 + 2000);
        });
    }
    function browserSpeech(text) {
        return new Promise(res => {
            const ss = window.speechSynthesis;
            if (!ss || !ss.getVoices().length) return res();
            const u = new SpeechSynthesisUtterance(text);
            u.onend = u.onerror = res;
            ss.speak(u);
            setTimeout(res, 15000);
        });
    }

    // ---------- Repeating alarm (SOS, manual emergency) ----------
    const alarms = new Map();
    let silenced = false, loop = null;
    const bar = document.createElement('div');
    bar.id = 'alarmBar';
    bar.hidden = true;
    bar.setAttribute('role', 'alert');
    bar.innerHTML = '<span class="ab-dot"></span><span class="ab-text"></span><button type="button" class="ab-btn">Silence alarm</button>';
    bar.querySelector('.ab-btn').addEventListener('click', () => { silenced = !silenced; renderBar(); if (!silenced) cue('sos'); });
    document.addEventListener('DOMContentLoaded', () => document.body.appendChild(bar));
    if (document.body) document.body.appendChild(bar);

    function renderBar() {
        bar.hidden = alarms.size === 0;
        const labels = [...alarms.values()];
        bar.querySelector('.ab-text').textContent = labels.length > 1 ? `${labels[0]} and ${labels.length - 1} more` : (labels[0] || '');
        bar.querySelector('.ab-btn').textContent = silenced ? 'Sound alarm again' : 'Silence alarm';
        bar.classList.toggle('is-silenced', silenced);
    }
    function startAlarm(key, label) {
        const isNew = !alarms.has(key);
        alarms.set(key, label);
        if (isNew) silenced = false;
        renderBar();
        if (isNew) cue('sos');
        if (!loop) loop = setInterval(() => { if (!silenced && alarms.size) cue('sos'); }, 6000);
    }
    function stopAlarm(key, quiet) {
        if (!alarms.delete(key)) return;
        if (!alarms.size) {
            clearInterval(loop); loop = null; silenced = false;
            if (!quiet) cue('clear');
        }
        renderBar();
    }
    function stopAllAlarms() {
        const had = alarms.size > 0;
        alarms.clear(); clearInterval(loop); loop = null; silenced = false; renderBar();
        return had;
    }

    // ---------- Hook into the dashboard ----------
    const playback = () => typeof isPlaybackMode !== 'undefined' && isPlaybackMode;

    // Server voice alerts: app.js calls detectAlertType -> playAlertTone -> speak.
    window.detectAlertType = function (msg) {
        const m = (msg || '').toLowerCase();
        if (m.includes('manual emergency')) return 'manual';
        if (m.includes('sos')) return 'sos';
        if (m.includes('earthquake') || m.includes('movement')) return 'quake';
        if (m.includes('fault')) return 'fault';
        if (m.includes('fire')) return 'fire';
        if (m.includes('flood') || m.includes('water')) return 'flood';
        if (m.includes('gas')) return 'gas';
        if (m.includes('life') || m.includes('intruder') || m.includes('motion')) return 'presence';
        return 'critical';
    };
    window.playAlertTone = function (type) {
        if (type === 'manual') { startAlarm('manual', 'Manual emergency raised by the operator'); return; }
        if (type === 'sos') return;                 // the SOS alarm loop already sounds
        cue(CUES[type] ? type : 'critical');
    };
    window.speak = text => say(text);

    // Node SOS: alarm while any node's SOS is on.
    const nodeState = {};
    const origUpdate = window.updateDeviceDisplay;
    if (typeof origUpdate === 'function') {
        window.updateDeviceDisplay = function (id, data, opts) {
            const out = origUpdate.apply(this, arguments);
            try {
                opts = opts || {};
                if (!data || opts.rerender || opts.fresh === false || playback()) return out;
                const sos = !!nodeIsSos(data);
                const risk = Number(data.risk_score) || 0;
                const prev = nodeState[id] || { sos: false, risk: 0 };
                nodeState[id] = { sos, risk };
                if (sos && !prev.sos) startAlarm('sos:' + id, `SOS pressed on ${id}`);
                if (!sos && prev.sos) { stopAlarm('sos:' + id); say(`${id} S O S has been cleared.`, { dedupeMs: 10000 }); }
                if (!sos && risk > 80 && prev.risk <= 80) cue('critical');
            } catch (e) { console.warn('alert audio', e); }
            return out;
        };
    }

    const origClear = window.clearEmergency;
    if (typeof origClear === 'function') {
        window.clearEmergency = function () {
            const out = origClear.apply(this, arguments);
            stopAllAlarms();
            cue('clear');
            say('Emergency cleared.', { dedupeMs: 5000 });
            return out;
        };
    }

    // PAGASA rainfall warnings: sound when the highest level rises to orange or red.
    const RANK = { Yellow: 1, Orange: 2, Red: 3 };
    let warnTop = null;
    function watchWarnings(data) {
        const feats = (data && data.pagasa && data.pagasa.features) || [];
        let top = 0, names = [];
        feats.forEach(f => {
            const p = f.properties || {}, r = RANK[p.alertlevel] || 0;
            if (r > top) { top = r; names = []; }
            if (r && r === top && p.name) names.push(String(p.name).split(',')[0].trim());
        });
        const first = warnTop === null, prev = warnTop || 0;
        warnTop = top;
        if (top >= 2 && top > prev && (!first || top === 3)) {
            const lvl = top === 3 ? 'Red' : 'Orange';
            const where = [...new Set(names)].slice(0, 3).join(', ');
            cue('warning');
            say(`${lvl} rainfall warning${where ? ' for ' + where : ''}.`, { key: 'warn:' + lvl + where });
        }
    }
    (function wrapWarnings(tries) {
        const fn = window.__versRenderWarnings;
        if (typeof fn !== 'function') { if (tries < 60) setTimeout(() => wrapWarnings(tries + 1), 500); return; }
        if (fn.__versAudio) return;
        const wrapped = function (data) { const r = fn.apply(this, arguments); try { watchWarnings(data); } catch (e) {} return r; };
        wrapped.__versAudio = true;
        window.__versRenderWarnings = wrapped;
    })(0);

    if (typeof socket !== 'undefined') {
        socket.on('warnings_update', d => { if (!window.versRewindActive) watchWarnings(d); });
        socket.on('new_public_report', d => {
            if (playback()) return;
            cue('report');
            const kind = (d && (d.report_type || d.type)) || 'incident';
            say(`New public report: ${kind}.`, { dedupeMs: 8000 });
        });
    }

    // ---------- Menu: test and mute ----------
    window.testVoice = function () {
        ac();
        cue('sos', true);
        setTimeout(() => cue('warning', true), 2300);
        setTimeout(() => cue('clear', true), 3800);
        const was = soundOn; soundOn = true;
        say('This is a test of the VERS emergency sounds.', { dedupeMs: 0 });
        soundOn = was;
    };
    function soundLabel() { return soundOn ? 'Turn alert sounds off' : 'Turn alert sounds on'; }
    function addMenuToggle() {
        document.querySelectorAll('a.ql-link').forEach(a => {
            if (!/testVoice\(\)/.test(a.getAttribute('onclick') || '') || a.dataset.audioMenu) return;
            a.dataset.audioMenu = '1';
            a.textContent = 'Test emergency sounds';
            const t = document.createElement('a');
            t.href = '#'; t.className = 'ql-link'; t.textContent = soundLabel();
            t.addEventListener('click', e => {
                e.preventDefault();
                soundOn = !soundOn;
                localStorage.setItem('vers_sound', soundOn ? 'on' : 'off');
                if (!soundOn) { queue.length = 0; if (window.speechSynthesis) speechSynthesis.cancel(); }
                t.textContent = soundLabel();
                if (soundOn) cue('tick');
                if (typeof showToast === 'function') showToast(soundOn ? 'Alert sounds on' : 'Alert sounds off', 'info');
            });
            a.after(t);
        });
    }

    // ---------- Volume rocker (station screen only) ----------
    const SPK = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9h4l5-4v14l-5-4H4z" fill="currentColor"/>';
    function buildVolume() {
        if (!KIOSK || document.getElementById('volRocker')) return;
        const host = document.querySelector('.topbar-center');
        if (!host) return;
        const box = document.createElement('div');
        box.id = 'volRocker';
        box.setAttribute('role', 'group');
        box.setAttribute('aria-label', 'Speaker volume');
        box.innerHTML =
            `<button type="button" class="vr-btn" data-d="-10" aria-label="Volume down">${SPK}<path d="M16 12h5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>` +
            `<button type="button" class="vr-level" aria-label="Mute or unmute">--</button>` +
            `<button type="button" class="vr-btn" data-d="10" aria-label="Volume up">${SPK}<path d="M16 12h5M18.5 9.5v5" stroke="currentColor" stroke-width="2.2" stroke-linecap="round"/></svg></button>`;
        host.appendChild(box);
        const level = box.querySelector('.vr-level');
        let state = { volume: null, muted: false };
        const show = s => {
            state = s;
            level.textContent = s.muted ? 'Muted' : (s.volume == null ? '--' : s.volume + '%');
            box.classList.toggle('is-muted', !!s.muted);
        };
        const send = body => fetch('/api/volume', { method: body ? 'POST' : 'GET', headers: { 'Content-Type': 'application/json' }, body: body ? JSON.stringify(body) : undefined })
            .then(r => r.json()).then(r => { if (r.status === 'ok') { show(r); return true; } }).catch(() => {});
        box.querySelectorAll('.vr-btn').forEach(b => b.addEventListener('click', () => {
            const v = Math.max(0, Math.min(100, Math.round(((state.volume || 0) + Number(b.dataset.d)) / 10) * 10));
            send({ volume: v, muted: false }).then(ok => { if (ok) cue('tick', true); });
        }));
        level.addEventListener('click', () => send({ muted: !state.muted }).then(ok => { if (ok && !state.muted) cue('tick', true); }));
        send();
        setInterval(send, 30000);
    }

    function init() { addMenuToggle(); buildVolume(); renderBar(); }
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();

    window.versAudio = { cue, say, startAlarm, stopAlarm, stopAllAlarms };
})();
