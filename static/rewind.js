/* VERS Rewind: replays a real, archived warning event on the operator map.
   Data: /static/rewind/<id>.json (built by build_rewind.py from PAGASA bulletins + GDACS track). */
(function () {
    const SPEEDS = [1, 3, 6, 12, 24];            // replay hours per second
    const STALE_H = 3;                       // a PAGASA bulletin is valid ~3 hours
    const LEVEL_COLOR = { Red: '#ff3838', Orange: '#ffa502', Yellow: '#ffd32a', Advisory: '#1ea7ff' };
    const PRESETS = {
        aug2026: { label: '5–15 Aug 2026 · Habagat, Dolphin, Maymay/Peilou', from: '2026-08-05T00:00:00+08:00', to: '2026-08-16T00:00:00+08:00' },
        last7: { label: 'Last 7 days (live log)', days: 7 },
    };
    let ev = null, t0 = 0, t1 = 0, now = 0, playing = false, speedIx = 2, timer = null, lastKey = '', loop = false, presetId = 'aug2026';
    let ui = null;

    const fmt = (ms, opts) => new Intl.DateTimeFormat('en-PH', Object.assign({ timeZone: 'Asia/Manila' }, opts)).format(new Date(ms));
    const when = ms => fmt(ms, { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) + ' · ' + fmt(ms, { hour: 'numeric', minute: '2-digit', hour12: true });
    const esc = s => String(s == null ? '' : s).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));

    function frameAt(ms) {
        let f = null;
        ev.frames.forEach((fr, i) => { if (Date.parse(fr.t) <= ms) f = Object.assign({ i }, fr); });
        return f;
    }

    function stormAt(storm, ms) {
        const tr = storm.track.map(p => ({ ms: Date.parse(p.t), lat: p.lat, lon: p.lon }));
        if (!tr.length || ms < tr[0].ms || ms > tr[tr.length - 1].ms + 12 * 3600e3) return null;
        const past = tr.filter(p => p.ms <= ms);
        const next = tr.find(p => p.ms > ms);
        const last = past[past.length - 1];
        let cur = last;
        if (next && next.ms - last.ms <= 24 * 3600e3) {
            const k = (ms - last.ms) / (next.ms - last.ms);
            cur = { lat: last.lat + (next.lat - last.lat) * k, lon: last.lon + (next.lon - last.lon) * k };
        }
        // break the track wherever GDACS has no fix for over a day
        const lines = [[]];
        past.forEach((p, i) => {
            if (i && p.ms - past[i - 1].ms > 24 * 3600e3) lines.push([]);
            lines[lines.length - 1].push([p.lon, p.lat]);
        });
        return { cur, lines, ended: !next };
    }

    function build(ms) {
        const fr = frameAt(ms);
        const pagasa = [];
        if (fr) Object.entries(fr.levels).forEach(([name, level]) => {
            const geom = ev.towns[name];
            if (!geom) return;
            const d = { Red: 'Serious FLOODING expected in low-lying areas.', Orange: 'FLOODING is THREATENING in flood-prone areas.', Yellow: 'Possible FLOODING in low-lying areas.', Advisory: 'Light to moderate with occasional heavy rains.' }[level];
            pagasa.push({ type: 'Feature', geometry: geom, properties: { name, alertlevel: level, description: d + ' (Archived bulletin ' + fr.no + ')' } });
        });
        const sts = [];
        const gdacs = [];
        (ev.storms || []).forEach(storm => {
            const st = stormAt(storm, ms);
            if (!st) return;
            sts.push(Object.assign({ name: storm.name }, st));
            // The current position goes first, so the dashboard puts the 🌀 icon there.
            const lines = st.lines.map(l => l.slice().reverse());
            lines[lines.length - 1] = [[st.cur.lon, st.cur.lat]].concat(lines[lines.length - 1]);
            lines.reverse();
            lines.forEach(l => { if (l.length === 1) l.push(l[0]); });
            gdacs.push({ type: 'Feature', geometry: { type: 'MultiLineString', coordinates: lines }, properties: {
                name: storm.name + ' (replay)', alertlevel: storm.alertlevel || 'Green', Class: 'Line_Track',
                severitydata: { severitytext: storm.severitytext },
                htmldescription: 'Historical track (JTWC via GDACS) at ' + when(ms) + '. Position ' + st.cur.lat.toFixed(1) + '°N ' + st.cur.lon.toFixed(1) + '°E.',
                url: { report: storm.report } } });
        });
        const st = sts;
        return { fr, st, data: { gdacs: { type: 'FeatureCollection', features: gdacs }, pagasa: { type: 'FeatureCollection', features: pagasa } } };
    }

    function render(force) {
        const b = build(now);
        // Re-draw the map only when the bulletin changes or the storm moves on (every 3 replay hours).
        const key = (b.fr ? b.fr.i : -1) + ':' + Math.floor(now / (3 * 3600e3));
        if (force || key !== lastKey) { lastKey = key; window.__versRenderWarnings(b.data); }
        updatePanel(b);
    }

    function updatePanel(b) {
        const fr = b.fr;
        ui.querySelector('.rw-clock').textContent = when(now);
        ui.querySelector('.rw-slider').value = String(now);
        const mm = fr && fr.metro_manila;
        const badge = ui.querySelector('.rw-mm');
        badge.textContent = fr ? (mm ? mm.toUpperCase() : 'NO WARNING') : '—';
        badge.style.background = mm ? LEVEL_COLOR[mm] : '#1c3a2b';
        badge.style.color = mm ? '#000' : '#9fd4b5';
        let info = '';
        const srcName = f => /^archive: /.test(f.source) ? f.source.slice(9) + ' (archived report)' : (/^pagasa/.test(f.source) ? 'PAGASA NCR-PRSD (logged live by VERS)' : 'Operator-posted bulletin');
        const title = f => /^\(/.test(f.no) ? 'PAGASA rainfall bulletin ' + f.no : 'PAGASA Heavy Rainfall Warning No. ' + f.no;
        if (!fr) info = 'No logged NCR-PRSD rainfall bulletin yet at this time.';
        else {
            const counts = {};
            Object.values(fr.levels).forEach(l => counts[l] = (counts[l] || 0) + 1);
            const parts = ['Red', 'Orange', 'Yellow', 'Advisory'].filter(l => counts[l]).map(l => `<span style="color:${LEVEL_COLOR[l]}">■</span> ${l} ${counts[l]}`);
            info = `<b>${esc(title(fr))}</b> · ${esc(when(Date.parse(fr.t)))}<br>`
                + (parts.length ? parts.join(' &nbsp; ') + ' towns/cities' : 'No rainfall warnings in effect.')
                + (fr.url ? `<br><a href="${esc(fr.url)}" target="_blank" rel="noopener">Source: ${esc(srcName(fr))}</a>` : `<br>Source: ${esc(srcName(fr))}`);
            if (fr.note) info += `<div class="rw-note">ⓘ ${esc(fr.note)}</div>`;
            const nxt = ev.frames[fr.i + 1];
            if (nxt && now - Date.parse(fr.t) > STALE_H * 3600e3)
                info += `<div class="rw-note rw-gap">⚠ No archived bulletin until ${esc(when(Date.parse(nxt.t)))}; still showing the last known one.</div>`;
        }
        ui.querySelector('.rw-info').innerHTML = info;
        ui.querySelector('.rw-storm').innerHTML = (b.st || []).map(x =>
            `🌀 <b>${esc(x.name.replace('Tropical Cyclone ', ''))}</b> ${x.ended ? '(last GDACS fix)' : ''} · ${x.cur.lat.toFixed(1)}°N ${x.cur.lon.toFixed(1)}°E`).join('<br>');
        const past = ev.events.filter(e => Date.parse(e.t) <= now).slice(-3).reverse();
        ui.querySelector('.rw-events').innerHTML = past.map(e =>
            `<div><span class="rw-et">${esc(fmt(Date.parse(e.t), { day: 'numeric', month: 'short' }))} ${esc(fmt(Date.parse(e.t), { hour: 'numeric', minute: '2-digit', hour12: true }))}</span> ${esc(e.text)} <a href="${esc(e.url)}" target="_blank" rel="noopener">source</a></div>`).join('');
    }

    function tick() {
        now += SPEEDS[speedIx] * 3600e3 / 10;
        if (now >= t1) {
            if (loop) { now = t0; lastKey = ''; } else { now = t1; setPlaying(false); }
        }
        render();
    }

    function setPlaying(p) {
        playing = p;
        clearInterval(timer);
        if (p) { if (now >= t1) now = t0; timer = setInterval(tick, 100); }
        ui.querySelector('.rw-play').textContent = p ? '⏸ Pause' : '▶ Play';
    }

    function view(which) {
        const map = window.__versMap;
        if (which === 'storm') map.flyToBounds([[12.5, 116.5], [29.5, 130]], { duration: 1.2 });
        else if (which === 'luzon') map.flyToBounds([[13.4, 119.8], [15.9, 122.3]], { duration: 1.2 });
        else map.flyToBounds([[14.35, 120.9], [14.8, 121.15]], { duration: 1.2 });
    }

    function makeUI() {
        ui = document.createElement('div');
        ui.id = 'rewindPanel';
        ui.innerHTML = `
          <div class="rw-banner">⏪ REWIND · HISTORICAL DATA — NOT A LIVE WARNING · <select class="rw-preset"></select></div>
          <div class="rw-row">
            <div class="rw-clock"></div>
            <div class="rw-mmwrap">Metro Manila <span class="rw-mm">—</span></div>
            <div class="rw-btns">
              <button class="rw-play">▶ Play</button>
              <button class="rw-speed">${SPEEDS[speedIx]}h/s</button>
              <button data-v="mm">Metro Manila</button><button data-v="luzon">Luzon</button><button data-v="storm">🌀 Typhoon</button>
              <button class="rw-exit">✕ Exit rewind</button>
            </div>
          </div>
          <input class="rw-slider" type="range" step="60000">
          <div class="rw-ticks"></div>
          <div class="rw-cols"><div class="rw-info"></div><div><div class="rw-storm"></div><div class="rw-events"></div></div></div>`;
        document.body.appendChild(ui);
        const sel = ui.querySelector('.rw-preset');
        sel.innerHTML = Object.entries(PRESETS).map(([k, p]) => `<option value="${k}" ${k === presetId ? 'selected' : ''}>${esc(p.label)}</option>`).join('');
        sel.onchange = () => { const id = sel.value; window.versRewind.stop(true); window.versRewind.start(id); };
        const s = ui.querySelector('.rw-slider');
        s.min = String(t0); s.max = String(t1);
        s.addEventListener('input', () => { now = Number(s.value); render(); });
        ui.querySelector('.rw-ticks').innerHTML = ev.frames.map(fr => {
            const x = (Date.parse(fr.t) - t0) / (t1 - t0) * 100;
            const c = fr.metro_manila ? LEVEL_COLOR[fr.metro_manila] : '#9fd4b5';
            return `<span title="${esc(fr.no)}" style="left:${x}%;background:${c}"></span>`;
        }).join('');
        ui.querySelector('.rw-play').onclick = () => setPlaying(!playing);
        ui.querySelector('.rw-speed').onclick = e => { speedIx = (speedIx + 1) % SPEEDS.length; e.target.textContent = SPEEDS[speedIx] + 'h/s'; };
        ui.querySelectorAll('[data-v]').forEach(b => b.onclick = () => view(b.dataset.v));
        ui.querySelector('.rw-exit').onclick = () => window.versRewind.stop();
    }

    window.versRewind = {
        async start(id, opts) {
            opts = opts || {};
            if (window.versRewindActive) return;
            presetId = PRESETS[id] ? id : 'aug2026';
            const p = PRESETS[presetId];
            const to = p.to || new Date().toISOString();
            const from = p.from || new Date(Date.now() - p.days * 864e5).toISOString();
            const res = await fetch('/api/rewind?from=' + encodeURIComponent(from) + '&to=' + encodeURIComponent(to));
            if (!res.ok) { showToast && showToast('Rewind: could not load the warning log (sign in as operator).'); return; }
            ev = (await res.json()).data;
            t0 = Date.parse(ev.range[0]); t1 = Math.min(Date.parse(ev.range[1]), Date.now()); now = t0; lastKey = ''; loop = !!opts.loop;
            window.versRewindActive = true;
            document.body.classList.add('rewind-on');
            document.getElementById('rewindToggleBtn')?.classList.add('is-active');
            makeUI();
            view('luzon');
            render(true);
            if (opts.autoplay) setPlaying(true);
        },
        stop(switching) {
            setPlaying(false);
            window.versRewindActive = false;
            document.body.classList.remove('rewind-on');
            document.getElementById('rewindToggleBtn')?.classList.remove('is-active');
            if (ui) ui.remove();
            ui = null;
            if (switching) return;
            fetch('/api/warnings').then(r => r.json()).then(r => window.__versRenderWarnings(r.data)).catch(() => {});
        },
        toggle() { window.versRewindActive ? this.stop() : this.start(presetId); }
    };

    const q = new URLSearchParams(location.search);
    if (q.get('rewind')) {
        const go = () => window.__versRenderWarnings ? window.versRewind.start(q.get('rewind'), { autoplay: q.get('autoplay') !== '0', loop: q.get('loop') === '1' }) : setTimeout(go, 500);
        setTimeout(go, 1500);
    }
})();
