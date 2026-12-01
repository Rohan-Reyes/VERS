(() => {
    const scene = document.getElementById('brgy'), svg = scene.querySelector('svg');
    const TEXT = {
        calm: 'Calm night. Nodes check in with the barangay hall.',
        typhoon: 'Typhoon. Power and cell signal fail. The design keeps nodes linked to the hall by radio.',
        quake: 'Earthquake. Nodes shake together, so the three-node check is met.',
        fire: 'Fire. The node on that roof reports smoke and heat to the hall.',
    };
    const rain = scene.querySelector('.ulan');
    for (let i = 0; i < 70; i++) {
        const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
        const x = (i * 173) % 1260, y = (i * 97) % 560;
        for (const [k, v] of Object.entries({ x1: x, y1: y, x2: x - 14, y2: y + 30 })) line.setAttribute(k, v);
        line.style.animationDelay = -(i % 10) * 0.07 + 's';
        rain.append(line);
    }
    const reduced = matchMedia('(prefers-reduced-motion: reduce)').matches;
    let paused = reduced;
    const pauseButton = document.getElementById('brgy-pause');
    function apply() {
        scene.classList.toggle('paused', paused);
        if (paused) svg.pauseAnimations(); else svg.unpauseAnimations();
        pauseButton.textContent = paused ? 'Play' : 'Pause';
        pauseButton.setAttribute('aria-pressed', paused);
    }
    const modes = [...scene.querySelectorAll('button[data-mode]')];
    modes.forEach(button => button.addEventListener('click', () => {
        scene.dataset.mode = button.dataset.mode;
        modes.forEach(b => b.setAttribute('aria-pressed', b === button));
        document.getElementById('brgy-text').textContent = TEXT[button.dataset.mode];
    }));
    pauseButton.addEventListener('click', () => { paused = !paused; apply(); });
    // Under reduced motion the CSS keeps the scene still, so there is nothing to play.
    if (reduced) pauseButton.hidden = true;
    apply();
})();
