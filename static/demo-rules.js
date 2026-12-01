// The demo's copy of the server rules: calculate_risk(), the earthquake consensus in on_message()
// and the handbook lookup in vers_advisory.py. Keep them in step.
(function (root) {
    const HANDBOOK = [[1, /fire|flame|smoke/], [2, /flood|water/], [3, /life form|intruder|occupancy/], [4, /gas|mq-2/], [5, /wind|weather|storm|typhoon/], [6, /earthquake/]];

    function assess(s, shaking) {
        let risk = 0;
        const found = [], faults = [];
        if (s.humidity <= 0 || s.humidity >= 100) faults.push('Humidity Sensor Saturated');
        if (s.gas >= 500) faults.push('Gas Sensor Saturated');
        if (s.sos) { risk += 100; found.push('Manual Emergency SOS'); }
        if (s.fire) { risk += 100; found.push('Fire'); }
        if (s.flood) { risk += 90; found.push('Flood'); }
        if (s.life) { risk += 80; found.push('Life Form Detected'); }
        if (s.gas > 200 && s.gas < 500) { risk += 75; found.push('Gas Leak'); }
        if (faults.length) { found.push('Hardware Fault (' + faults.join(', ') + ')'); risk = Math.max(risk, 30); }
        risk = Math.min(risk, 100);
        let localOnly = false;
        if (shaking >= 3) { risk = 100; found.push('Earthquake (System-Wide Warning)'); }
        else if (shaking > 0) { risk = Math.max(risk, 51); found.push('Movement (Localized)'); localOnly = true; }
        const alert = risk > 51 || (risk > 50 && !localOnly) || faults.length > 0;
        const text = found.join(' ').toLowerCase();
        const sections = alert ? HANDBOOK.filter(([, words]) => words.test(text)).map(([n]) => n) : [];
        return { risk, found, faulty: faults.length > 0, alert, sections };
    }
    root.VersRules = { assess };
    if (typeof module !== 'undefined') module.exports = { assess };
})(typeof window !== 'undefined' ? window : globalThis);
