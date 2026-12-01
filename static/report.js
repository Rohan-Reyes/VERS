const $ = id => document.getElementById(id);
const fail = text => { $('formError').textContent = text; $('formError').hidden = false; };
let previewUrl;

$('locBtn').addEventListener('click', () => {
    const status = $('locStatus');
    if (!navigator.geolocation) { status.textContent = 'This browser cannot share a location. Describe the place above.'; return; }
    $('locBtn').disabled = true;
    status.textContent = 'Finding your location';
    navigator.geolocation.getCurrentPosition(pos => {
        $('lat').value = pos.coords.latitude;
        $('lon').value = pos.coords.longitude;
        status.textContent = 'Location added: ' + pos.coords.latitude.toFixed(5) + ', ' + pos.coords.longitude.toFixed(5);
        $('locBtn').disabled = false;
        $('locBtn').textContent = 'Update my location';
    }, () => {
        status.textContent = 'Location was not shared. Allow location access, or describe the place above.';
        $('locBtn').disabled = false;
    }, { enableHighAccuracy: true, timeout: 10000 });
});

$('imageInput').addEventListener('change', () => {
    const file = $('imageInput').files[0], preview = $('imagePreview');
    if (previewUrl) URL.revokeObjectURL(previewUrl);
    previewUrl = file && URL.createObjectURL(file);
    if (file) preview.src = previewUrl; else preview.removeAttribute('src');
    preview.hidden = !file;
});

$('reportForm').addEventListener('submit', async event => {
    event.preventDefault();
    const button = $('submitBtn'), file = $('imageInput').files[0];
    $('formError').hidden = true;
    if (file && file.size > 10 * 1024 * 1024) return fail('The photo is over 10 MB. Choose a smaller one or send without it.');
    button.disabled = true;
    button.textContent = 'Sending report';
    const body = new FormData();
    for (const id of ['report_type', 'description', 'reporter_name']) body.append(id, $(id).value);
    for (const id of ['lat', 'lon']) body.append(id, $(id).value || 0);
    if (file) body.append('image', file);
    try {
        const response = await fetch('/api/reports/submit', { method: 'POST', body });
        const data = await response.json().catch(() => ({}));
        if (response.ok) {
            $('reportId').textContent = data.id;
            $('formView').hidden = true;
            $('successView').hidden = false;
            $('successView').focus();
            return;
        }
        fail(data.message || (response.status === 429 ? 'Too many reports were sent. Wait a minute and try again.' : 'The report was not sent. Try again.'));
    } catch { fail('The report was not sent. Check your connection and try again; your text is still here.'); }
    button.disabled = false;
    button.textContent = 'Send report';
});
