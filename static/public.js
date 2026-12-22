const $ = id => document.getElementById(id);
const add = (parent, tag, text) => { const el = document.createElement(tag); el.textContent = text; parent.append(el); return el; };
const time = value => new Date(value).toLocaleString([], { dateStyle: 'medium', timeStyle: 'short' });
const set = (id, text) => { if ($(id).textContent !== text) $(id).textContent = text; };
const CAVEAT = 'Conditions can change before a bulletin is updated.';
const LEVELS = ['Red', 'Orange', 'Yellow', 'Advisory'];

function board(level, title, text) {
    $('board').dataset.level = level;
    set('board-title', title);
    set('board-text', text);
}

function render(data) {
    for (const name of ['pagasa', 'gdacs', 'usgs']) {
        const feed = data.feeds[name];
        $(name + '-status').dataset.fresh = feed.fresh;
        set(name + '-status', !feed.updated ? 'Waiting for the first successful check'
            : (feed.fresh ? 'Up to date, checked ' : 'Delayed, last checked ') + time(feed.updated));
    }
    const fresh = data.feeds.pagasa.fresh;
    const top = LEVELS.find(level => data.rainfall[level].length);
    for (const level of LEVELS) {
        const areas = data.rainfall[level];
        set('areas-' + level, areas.length ? areas.join('; ') : fresh ? 'No areas found' : 'Unknown, feed delayed');
    }
    if (top) board(top.toLowerCase(), (top === 'Advisory' ? 'Rainfall advisory' : top + ' rainfall warning') + ' in effect',
        (fresh ? '' : 'This information is delayed. ') + 'Areas listed at this level: ' + data.rainfall[top].length + '.');
    else if (fresh) board('none', 'No rainfall warning found', 'VERS found none in the latest PAGASA NCR bulletin. ' + CAVEAT);
    else board('unknown', 'Rainfall warnings unavailable', 'VERS has not read a recent bulletin. Check PAGASA directly.');

    set('bulletin', [data.bulletin.issued && 'Bulletin issued ' + time(data.bulletin.issued) + '.',
        data.bulletin.unmatched.length && 'VERS could not place: ' + data.bulletin.unmatched.join('; ') + '.'].filter(Boolean).join(' '));
    $('cyclones').replaceChildren();
    for (const c of data.cyclones) {
        const p = add($('cyclones'), 'p', '');
        add(p, 'strong', c.name);
        p.append(' ' + [c.level && c.level + ' alert (GDACS)', c.strength].filter(Boolean).join('. ') + '. ');
        add(p, 'span', c.in_par ? 'Inside the Philippine Area of Responsibility.'
            : 'Outside PAR, about ' + c.distance_km.toLocaleString() + ' km from Metro Manila.');
        if (c.report && /^https:\/\//.test(c.report)) {
            p.append(' ');
            const a = add(p, 'a', 'GDACS report');
            a.href = c.report; a.rel = 'noopener'; a.target = '_blank';
        }
    }
    if (!data.cyclones.length || !data.feeds.gdacs.fresh)
        add($('cyclones'), 'p', data.feeds.gdacs.fresh ? 'GDACS lists no tropical cyclone inside or near PAR.' : 'The GDACS feed is delayed, so this list may be incomplete.');

    $('suspension').replaceChildren();
    if (data.suspension) {
        add($('suspension'), 'p', data.suspension.level + ': ' + data.suspension.scope);
        if (data.suspension.reason) add($('suspension'), 'p', data.suspension.reason);
        add($('suspension'), 'p', 'Issued by ' + data.suspension.issued_by + ', ' + time(data.suspension.timestamp)).className = 'note';
    } else add($('suspension'), 'p', 'No announcement recorded in VERS. Check your LGU or school.');

    $('quakes').replaceChildren();
    for (const q of data.earthquakes) {
        const li = add($('quakes'), 'li', '');
        const a = add(li, 'a', 'M' + Number(q.magnitude).toFixed(1) + ', ' + q.place);
        a.href = 'https://earthquake.usgs.gov/earthquakes/eventpage/' + encodeURIComponent(q.id);
        a.rel = 'noopener'; a.target = '_blank';
        li.append(', ' + time(q.epoch_ms));
    }
    $('quake-section').hidden = !data.earthquakes.length;
}

async function refresh() {
    try {
        const response = await fetch('/api/public/summary', { signal: AbortSignal.timeout(10000) });
        if (!response.ok) throw new Error(response.status);
        render(await response.json());
    } catch {
        board('unknown', 'Rainfall warnings unavailable', 'VERS cannot be reached right now. Check PAGASA directly.');
        for (const level of LEVELS) set('areas-' + level, 'Unknown');
        for (const id of ['cyclones', 'suspension']) { $(id).replaceChildren(); add($(id), 'p', 'Unknown, VERS cannot be reached.'); }
        $('quake-section').hidden = true;
        for (const name of ['pagasa', 'gdacs', 'usgs']) { $(name + '-status').dataset.fresh = 'false'; set(name + '-status', 'Status unavailable'); }
    }
}

$('check').addEventListener('click', () => {
    const button = $('check'), out = $('check-result');
    const done = text => { out.textContent = text; out.hidden = false; button.disabled = false; button.textContent = 'Check my location'; };
    if (!navigator.geolocation) return done('This browser cannot share a location. Find your area in the list below.');
    button.disabled = true;
    button.textContent = 'Finding your location';
    navigator.geolocation.getCurrentPosition(async pos => {
        try {
            const response = await fetch('/api/public/area-check', {
                method: 'POST', headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ lat: pos.coords.latitude, lon: pos.coords.longitude }) });
            const data = await response.json().catch(() => ({}));
            if (!response.ok) return done(data.message || 'The check could not run. Wait a minute and try again.');
            const hit = data.warnings[0], fresh = data.feeds.pagasa.fresh;
            if (hit) done((fresh ? '' : 'The PAGASA feed is delayed, so this may be out of date. ') + hit.level + ' level at ' + hit.area + '. ' + hit.effect);
            else if (fresh && !data.complete) done('VERS could not place every area in this bulletin, so it cannot rule out a warning for you. Read the PAGASA bulletin.');
            else done(fresh ? 'VERS found no warning for your location. ' + CAVEAT : 'VERS cannot confirm your area because the PAGASA feed is delayed. Check PAGASA directly.');
        } catch { done('VERS cannot be reached. Check your connection and try again.'); }
    }, () => done('Location was not shared. Allow location access, or find your area in the list below.'), { timeout: 10000 });
});

refresh();
setInterval(refresh, 60000);
