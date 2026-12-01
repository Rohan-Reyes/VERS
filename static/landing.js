const $ = id => document.getElementById(id);

// Live warning strip
const show = (level, title, text) => { $('live').dataset.level = level; $('live-title').textContent = title; $('live-text').textContent = text; };
async function refresh() {
    try {
        const response = await fetch('/api/public/summary', { signal: AbortSignal.timeout(10000) });
        if (!response.ok) throw new Error(response.status);
        const data = await response.json(), fresh = data.feeds.pagasa.fresh;
        const top = ['Red', 'Orange', 'Yellow', 'Advisory'].find(level => data.rainfall[level].length);
        if (top) show(top.toLowerCase(), (top === 'Advisory' ? 'Rainfall advisory' : top + ' rainfall warning') + ' in effect',
            fresh ? 'See the affected areas' : 'This information is delayed. Check PAGASA.');
        else if (fresh) show('none', 'No red, orange or yellow warning found', 'VERS may miss advisories. Read the bulletin too.');
        else throw new Error('stale');
    } catch { show('unknown', 'Rainfall warnings unavailable', 'Check PAGASA directly.'); }
}
refresh();
setInterval(refresh, 60000);
if (matchMedia('(prefers-reduced-motion: reduce)').matches) document.querySelector('.pulse').remove();

// Interactive demo
const shaking = new Set();
const names = { 1: 'fire', 2: 'flood', 3: 'life form', 4: 'gas', 5: 'weather' };
const SCENES = {
    calm: { gas: 60, humidity: 65 }, fire: { gas: 340, humidity: 35, fire: true }, flood: { gas: 60, humidity: 90, flood: true },
    bump: { gas: 60, humidity: 65, shake: ['1'] }, quake: { gas: 60, humidity: 65, shake: ['1', '2', '3'] }, fault: { gas: 500, humidity: 65 },
};

function draw() {
    const s = { gas: +$('d-gas').value, humidity: +$('d-humidity').value };
    for (const key of ['fire', 'flood', 'life', 'sos']) s[key] = $('d-' + key).checked;
    const r = VersRules.assess(s, shaking.size);
    const state = r.alert ? (r.faulty && r.risk < 50 ? 'fault' : 'alert') : r.risk > 50 ? 'watch' : 'calm';
    $('d-gas-out').textContent = s.gas;
    $('d-humidity-out').textContent = s.humidity + '%';
    $('demo').dataset.state = state;
    $('d-score').textContent = r.risk;
    $('d-meter').style.width = r.risk + '%';
    $('d-state').textContent = { calm: 'No alert', watch: 'Dashboard notice only', fault: 'Sensor fault, needs checking', alert: 'Alert raised' }[state];
    $('d-found').textContent = r.found.join(', ') || 'Nothing detected';
    $('d-count').textContent = shaking.size + ' of 3 nodes shaking';
    $('d-hand').textContent = !r.alert ? 'No draft needed'
        : r.sections.length ? 'Draft for an operator, using handbook section ' + r.sections.map(n => n + ' (' + names[n] + ')').join(', ')
        : r.faulty ? 'Asks the operator to verify the sensor' : 'No matching handbook section. The operator decides.';
    document.querySelectorAll('[data-node]').forEach(el => {
        const on = shaking.has(el.dataset.node);
        el.classList.toggle('on', on);
        if (el.tagName === 'BUTTON') { el.setAttribute('aria-pressed', on); el.textContent = 'Node ' + el.dataset.node + (on ? ' shaking' : ' still'); }
    });
}

function scene(name) {
    const v = SCENES[name];
    $('d-gas').value = v.gas;
    $('d-humidity').value = v.humidity;
    for (const key of ['fire', 'flood', 'life', 'sos']) $('d-' + key).checked = !!v[key];
    shaking.clear();
    (v.shake || []).forEach(n => shaking.add(n));
    draw();
}

$('demo').addEventListener('input', draw);
document.querySelectorAll('[data-scene]').forEach(b => b.addEventListener('click', () => scene(b.dataset.scene)));
document.querySelectorAll('button[data-node]').forEach(b => b.addEventListener('click', () => {
    if (!shaking.delete(b.dataset.node)) shaking.add(b.dataset.node);
    draw();
}));
scene('calm');

// Screens
document.querySelectorAll('.tabs button').forEach(tab => tab.addEventListener('click', () => {
    document.querySelectorAll('.tabs button').forEach(t => t.setAttribute('aria-pressed', t === tab));
    document.querySelectorAll('.screens figure').forEach(f => { f.hidden = f.id !== tab.dataset.screen; });
}));

// Presentation mode: fullscreen, one section at a time, arrow keys or on-screen buttons.
const slides = [...document.querySelectorAll('[data-slide]')];
let at = 0;
const presenting = () => document.body.classList.contains('presenting');
function go(i) {
    at = Math.max(0, Math.min(slides.length - 1, i));
    slides.forEach((s, n) => s.classList.toggle('current', n === at));
    $('p-count').textContent = (at + 1) + ' / ' + slides.length;
    scrollTo(0, 0);
}
function leave() {
    document.body.classList.remove('presenting');
    if (document.fullscreenElement) document.exitFullscreen();
}
$('present').addEventListener('click', () => {
    document.body.classList.add('presenting');
    document.documentElement.requestFullscreen?.().catch(() => {});
    go(0);
});
$('p-prev').addEventListener('click', () => go(at - 1));
$('p-next').addEventListener('click', () => go(at + 1));
$('p-exit').addEventListener('click', leave);
document.addEventListener('fullscreenchange', () => { if (!document.fullscreenElement) document.body.classList.remove('presenting'); });
document.addEventListener('keydown', e => {
    if (!presenting()) return;
    if (e.key === 'Escape') return leave();
    if (e.target.matches?.('input')) return;
    if (e.key === 'ArrowRight' || e.key === 'PageDown') { e.preventDefault(); go(at + 1); }
    if (e.key === 'ArrowLeft' || e.key === 'PageUp') { e.preventDefault(); go(at - 1); }
});
