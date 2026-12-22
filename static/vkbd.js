/* VERS on-screen keyboard for the station's touch display (kiosk only).
   Opens when a text field gets focus, never takes focus itself, and types into
   the field exactly like a real keyboard (input events, Enter submits). */
(function () {
    'use strict';
    if (!document.documentElement.classList.contains('kiosk')) return;

    const TEXTY = /^(text|search|email|password|tel|url|number)$/;
    const LAYOUTS = {
        abc: [
            ['q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p'],
            ['a', 's', 'd', 'f', 'g', 'h', 'j', 'k', 'l'],
            ['{shift}', 'z', 'x', 'c', 'v', 'b', 'n', 'm', '{bksp}'],
            ['{sym}', ',', '{space}', '.', '{enter}', '{hide}']
        ],
        sym: [
            ['1', '2', '3', '4', '5', '6', '7', '8', '9', '0'],
            ['-', '/', ':', ';', '(', ')', '&', '@', '"', '#'],
            ['%', '+', '=', '_', '?', '!', "'", '*', '{bksp}'],
            ['{abc}', ',', '{space}', '.', '{enter}', '{hide}']
        ]
    };
    const LABEL = { '{shift}': 'Shift', '{bksp}': 'Delete', '{sym}': '123', '{abc}': 'ABC', '{space}': 'Space', '{enter}': 'Enter', '{hide}': 'Hide' };

    let target = null, layout = 'abc', shift = false;
    const kb = document.createElement('div');
    kb.id = 'vkbd';
    kb.hidden = true;
    kb.setAttribute('aria-hidden', 'true');
    // Keep focus in the field: pressing a key must not blur it.
    kb.addEventListener('pointerdown', e => e.preventDefault());
    kb.addEventListener('mousedown', e => e.preventDefault());

    function render() {
        kb.innerHTML = '';
        LAYOUTS[layout].forEach(row => {
            const r = document.createElement('div');
            r.className = 'vk-row';
            row.forEach(k => {
                const b = document.createElement('button');
                b.type = 'button';
                b.tabIndex = -1;
                b.className = 'vk-key';
                b.dataset.k = k;
                if (LABEL[k]) {
                    b.textContent = LABEL[k];
                    b.classList.add('vk-fn', 'vk-' + k.slice(1, -1));
                } else {
                    b.textContent = shift ? k.toUpperCase() : k;
                }
                if (k === '{shift}' && shift) b.classList.add('is-on');
                r.appendChild(b);
            });
            kb.appendChild(r);
        });
    }

    function fire(el, type) { el.dispatchEvent(new Event(type, { bubbles: true })); }
    function keyEvents(el, key) {
        ['keydown', 'keypress', 'keyup'].forEach(t => el.dispatchEvent(new KeyboardEvent(t, { key, code: key, keyCode: key === 'Enter' ? 13 : 0, which: key === 'Enter' ? 13 : 0, bubbles: true, cancelable: true })));
    }
    function canRange(el) { try { return typeof el.selectionStart === 'number'; } catch (e) { return false; } }

    function insert(text) {
        const el = target;
        if (!el) return;
        if (el.maxLength > 0 && el.value.length >= el.maxLength) return;
        if (canRange(el)) el.setRangeText(text, el.selectionStart, el.selectionEnd, 'end');
        else el.value += text;
        fire(el, 'input');
    }
    function backspace() {
        const el = target;
        if (!el) return;
        if (canRange(el)) {
            const s = el.selectionStart, e = el.selectionEnd;
            if (s !== e) el.setRangeText('', s, e, 'end');
            else if (s > 0) el.setRangeText('', s - 1, s, 'end');
        } else {
            el.value = el.value.slice(0, -1);
        }
        fire(el, 'input');
    }

    kb.addEventListener('click', e => {
        const b = e.target.closest('.vk-key');
        if (!b || !target) return;
        const k = b.dataset.k;
        switch (k) {
            case '{shift}': shift = !shift; render(); return;
            case '{sym}': layout = 'sym'; shift = false; render(); return;
            case '{abc}': layout = 'abc'; render(); return;
            case '{bksp}': backspace(); return;
            case '{space}': insert(' '); return;
            case '{hide}': target.blur(); hide(); return;
            case '{enter}':
                if (target.tagName === 'TEXTAREA') { insert('\n'); return; }
                keyEvents(target, 'Enter');
                fire(target, 'change');
                if (target.form && !target.form.hasAttribute('novalidate') && typeof target.form.requestSubmit === 'function') {
                    try { target.form.requestSubmit(); } catch (err) {}
                }
                target.blur(); hide();
                return;
            default:
                insert(shift ? k.toUpperCase() : k);
                if (shift) { shift = false; render(); }
        }
    });

    function show(el) {
        target = el;
        const wantSym = el.type === 'number' || el.type === 'tel' || el.inputMode === 'numeric' || el.inputMode === 'decimal';
        layout = wantSym ? 'sym' : 'abc';
        shift = false;
        render();
        kb.hidden = false;
        document.documentElement.classList.add('vkbd-open');
        document.documentElement.style.setProperty('--vkbd-h', kb.offsetHeight + 'px');
        // Keep the field visible above the keyboard.
        requestAnimationFrame(() => {
            const r = el.getBoundingClientRect();
            if (r.bottom > window.innerHeight - kb.offsetHeight - 12) el.scrollIntoView({ block: 'center', behavior: 'smooth' });
        });
    }
    function hide() {
        kb.hidden = true;
        target = null;
        document.documentElement.classList.remove('vkbd-open');
    }

    function editable(el) {
        if (!el || el.disabled || el.readOnly) return false;
        if (el.tagName === 'TEXTAREA') return true;
        return el.tagName === 'INPUT' && TEXTY.test(el.type || 'text');
    }
    document.addEventListener('focusin', e => { if (editable(e.target)) show(e.target); });
    document.addEventListener('focusout', () => {
        setTimeout(() => { if (!editable(document.activeElement)) hide(); }, 120);
    });

    function mount() { document.body.appendChild(kb); }
    if (document.body) mount(); else document.addEventListener('DOMContentLoaded', mount);
})();
