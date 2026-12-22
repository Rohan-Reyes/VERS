/* VERS touch mode: big targets on touch screens and the HDMI kiosk. Loaded first in <head>. */
(function () {
    const q = new URLSearchParams(location.search);
    if (q.has('kiosk')) localStorage.setItem('vers_kiosk', '1');
    const kiosk = localStorage.getItem('vers_kiosk') === '1';
    const coarse = window.matchMedia && matchMedia('(any-pointer: coarse)').matches;
    if (kiosk || coarse) document.documentElement.classList.add('touch-ui');
    if (kiosk) {
        document.documentElement.classList.add('kiosk');
        // no long-press context menu / text callouts on the wall screen
        document.addEventListener('contextmenu', e => e.preventDefault());
    }
})();
