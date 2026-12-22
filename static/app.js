function escapeVersHtml(value) {
    const entities = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
    return String(value ?? '').replace(/[&<>"']/g, char => entities[char]);
}

const OWM_API_KEY = "__OWM_API_KEY__";

        // -- Text to Speech Setup --
        const synth = window.speechSynthesis;
        let voiceQueue = [];
        let isSpeaking = false;

        function speak(text) {
            voiceQueue.push(text);
            processVoiceQueue();
        }

        function processVoiceQueue() {
            if (isSpeaking || voiceQueue.length === 0) return;
            const text = voiceQueue.shift();
            const utterance = new SpeechSynthesisUtterance(text);
            
            const voices = synth.getVoices();
            const alertVoice = voices.find(v => v.name.includes('Google UK English Male') || v.name.includes('Samantha') || v.name.includes('Daniel')) || voices[0];
            if (alertVoice) utterance.voice = alertVoice;
            
            utterance.rate = 1.05;
            utterance.pitch = 1.1;
            utterance.onstart = () => { const el = document.getElementById('voiceStatus'); if (el) el.textContent = '🔊 Speaking...'; };
            utterance.onend = () => {
                isSpeaking = false;
                const el = document.getElementById('voiceStatus'); if (el) el.textContent = '🔇 TTS Ready';
                processVoiceQueue();
            };
            isSpeaking = true;
            synth.speak(utterance);
        }

        function testVoice() { speak("Voice synthesis systems online and ready."); }
        speechSynthesis.onvoiceschanged = () => { console.log("Voices loaded."); };

        // -- Web Audio Alert Tones (Feature 12) --
        function playAlertTone(type) {
            try {
                const ctx = new (window.AudioContext || window.webkitAudioContext)();
                const gainNode = ctx.createGain();
                gainNode.connect(ctx.destination);
                gainNode.gain.setValueAtTime(0.3, ctx.currentTime);

                if (type === 'fire') {
                    // 3 rapid high-pitched beeps at 880Hz, 100ms each
                    [0, 0.15, 0.3].forEach(offset => {
                        const osc = ctx.createOscillator();
                        osc.type = 'square';
                        osc.frequency.setValueAtTime(880, ctx.currentTime + offset);
                        osc.connect(gainNode);
                        osc.start(ctx.currentTime + offset);
                        osc.stop(ctx.currentTime + offset + 0.1);
                    });
                    setTimeout(() => ctx.close(), 700);
                } else if (type === 'flood') {
                    // Low descending sweep 300->150Hz over 600ms
                    const osc = ctx.createOscillator();
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(300, ctx.currentTime);
                    osc.frequency.linearRampToValueAtTime(150, ctx.currentTime + 0.6);
                    osc.connect(gainNode);
                    osc.start(ctx.currentTime);
                    osc.stop(ctx.currentTime + 0.6);
                    setTimeout(() => ctx.close(), 800);
                } else if (type === 'gas') {
                    // Oscillating mid tone 440Hz +-50Hz wobble at 4Hz, 400ms
                    const osc = ctx.createOscillator();
                    const lfo = ctx.createOscillator();
                    const lfoGain = ctx.createGain();
                    lfo.frequency.setValueAtTime(4, ctx.currentTime);
                    lfoGain.gain.setValueAtTime(50, ctx.currentTime);
                    lfo.connect(lfoGain);
                    lfoGain.connect(osc.frequency);
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(440, ctx.currentTime);
                    osc.connect(gainNode);
                    lfo.start(ctx.currentTime);
                    osc.start(ctx.currentTime);
                    osc.stop(ctx.currentTime + 0.4);
                    lfo.stop(ctx.currentTime + 0.4);
                    setTimeout(() => ctx.close(), 600);
                } else if (type === 'life_form') {
                    // 2 short beeps at 600Hz, 80ms each
                    [0, 0.13].forEach(offset => {
                        const osc = ctx.createOscillator();
                        osc.type = 'sine';
                        osc.frequency.setValueAtTime(600, ctx.currentTime + offset);
                        osc.connect(gainNode);
                        osc.start(ctx.currentTime + offset);
                        osc.stop(ctx.currentTime + offset + 0.08);
                    });
                    setTimeout(() => ctx.close(), 500);
                } else {
                    // Default: single medium beep 500Hz, 200ms
                    const osc = ctx.createOscillator();
                    osc.type = 'sine';
                    osc.frequency.setValueAtTime(500, ctx.currentTime);
                    osc.connect(gainNode);
                    osc.start(ctx.currentTime);
                    osc.stop(ctx.currentTime + 0.2);
                    setTimeout(() => ctx.close(), 400);
                }
            } catch(e) { console.warn('AudioContext not available', e); }
        }

        function detectAlertType(msg) {
            const m = (msg || '').toLowerCase();
            if (m.includes('fire')) return 'fire';
            if (m.includes('flood') || m.includes('water')) return 'flood';
            if (m.includes('gas')) return 'gas';
            if (m.includes('life') || m.includes('intruder') || m.includes('motion')) return 'life_form';
            return 'default';
        }

        // -- Socket.IO Setup --
        const socket = io('/dashboard');
        
        socket.on('connect', () => {
            document.getElementById('socketStatus').innerHTML = 'Online <span class="sensor-status status-ok"></span>';
            updateGlobalBadge();
            setConnBanner(true);
        });

        socket.on('disconnect', () => {
            document.getElementById('socketStatus').innerHTML = 'Offline <span class="sensor-status status-warning"></span>';
            setConnBanner(false);
        });

        window.addEventListener('online',  () => setConnBanner(true));
        window.addEventListener('offline', () => setConnBanner(false));

        function setConnBanner(isOnline) {
            const b = document.getElementById('connBanner');
            if (isOnline) {
                b.textContent = 'Online';
                b.style.color = '#00ff66';
                b.classList.remove('offline-pulse');
            } else {
                b.textContent = 'Offline mode';
                b.style.color = '#fa0';
                b.classList.add('offline-pulse');
            }
        }

        socket.on('sensor_update', (data) => {
            if (isPlaybackMode) return;
            updateDeviceDisplay(data.device_id, data.payload);
            addOrUpdateMarker(data.device_id, data.payload.lat, data.payload.lon, data.payload);
        });

        socket.on('voice_alert', (data) => {
            if (isPlaybackMode) return;
            playAlertTone(detectAlertType(data.message));
            speak(data.message);
            addAlert('alert', `<strong>VOICE ALERT:</strong> ${data.message}`, data.device);
            
            // Feature 4: Automated Evacuation Routing
            if (data.priority === 'high' && data.device && markers[data.device]) {
                const devLatLng = markers[data.device].getLatLng();
                const evapCenters = EMERGENCY_SERVICES.filter(es => es.type === 'Evacuation Center');
                if (evapCenters.length > 0) {
                    let nearest = evapCenters[0];
                    let minDist = devLatLng.distanceTo(L.latLng(nearest.lat, nearest.lon));
                    evapCenters.forEach(es => {
                        let dist = devLatLng.distanceTo(L.latLng(es.lat, es.lon));
                        if (dist < minDist) { minDist = dist; nearest = es; }
                    });
                    
                    const distKm = (minDist / 1000).toFixed(2);
                    const etaMins = Math.round((minDist / 1000) / 5 * 60);
                    
                    const evapLine = L.polyline([devLatLng, [nearest.lat, nearest.lon]], {
                        color: 'green', weight: 4, dashArray: '10, 10'
                    }).addTo(map).bindPopup(`<b>To ${nearest.name}</b><br>Distance: ${distKm} km<br>ETA (Walking): ${etaMins} mins`);
                    
                    const pulsingMarker = L.marker([nearest.lat, nearest.lon], {
                        icon: L.divIcon({ className: 'pulsing-evac' })
                    }).addTo(map);
                    
                    setTimeout(() => {
                        if (map.hasLayer(evapLine)) map.removeLayer(evapLine);
                        if (map.hasLayer(pulsingMarker)) map.removeLayer(pulsingMarker);
                    }, 5 * 60 * 1000);
                }
            }
        });

        socket.on('alert_ack', (data) => {
            const entry = document.getElementById('alert-entry-' + data.timestamp);
            if (entry) {
                entry.classList.remove('unacked');
                entry.classList.add('acked');
                const btn = entry.querySelector('.ack-btn');
                if (btn) {
                    btn.textContent = '\u2713 Acknowledged';
                    btn.disabled = true;
                    btn.style.background = '#444';
                }
            }
        });

        socket.on('operator_broadcast', (data) => {
            showToast("📢 Broadcast: " + data.message, "info");
            addAlert('broadcast', `<strong>[BROADCAST]:</strong> ` + data.message + ` (` + data.timestamp + `)`);
        });

        socket.on('class_suspension_update', (data) => {
            showToast("🎒 Class Suspension Alert: " + data.level, "warning");
            if (typeof renderClassSuspension === 'function') {
                renderClassSuspension(data, 'official');
            }
        });

        socket.on('ai_analysis', (data) => {
            if (isPlaybackMode) return;
            
            const match = data.analysis.match(/^\[(.*?)\] ([\s\S]*)$/);
            const source = match ? match[1] : 'VERS';
            const draft = match ? match[2] : data.analysis;
            const aiStatus = document.getElementById('aiEngineStatus');
            if (aiStatus) aiStatus.textContent = source;
            const device = escapeVersHtml(data.device_id);
            const references = escapeVersHtml((data.references || []).join(' · ')) || 'No matching protocol';
            const htmlContent = `
                <div class="advisory-draft">
                    <strong>Advisory draft · ${device}</strong>
                    <small>${escapeVersHtml(source)} · Review before dispatch</small>
                    <textarea id="override_text_${device}" aria-label="Advisory draft">${escapeVersHtml(draft)}</textarea>
                    <small>${references}</small>
                    <button type="button" class="btn btn-orange" data-advisory-device="${device}">Dispatch &amp; announce</button>
                </div>
            `;
            addAlert('info', htmlContent);
        });

        socket.on('operator_override', (data) => {
            speak(data.instruction);
            addAlert('alert', `<strong>📢 DISPATCH OVERRIDE (${data.device_id}):</strong> ${data.instruction}`);
        });

        document.addEventListener('click', (event) => {
            const button = event.target.closest('[data-advisory-device]');
            if (button) dispatchOverride(button.dataset.advisoryDevice);
        });

        function dispatchOverride(deviceId) {
            const val = document.getElementById('override_text_' + deviceId).value;
            fetch('/api/dispatch', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({
                    device_id: deviceId,
                    instruction: val
                })
            }).catch(e => alert("Dispatch error: " + e));
        }

        function addAlert(type, htmlContent, deviceId) {
            const alertDiv = document.getElementById('alerts');
            const noData = document.getElementById('nodata');
            if(noData) noData.remove();

            const timeStr = new Date().toLocaleTimeString();
            const ts = Date.now();
            
            // Anti-thrashing: check if similar alert exists
            const existing = Array.from(alertDiv.children).find(el => el.dataset.content === htmlContent);
            if (existing) {
                // Just update timestamp, prevent DOM jump
                const tsSpan = existing.querySelector('.alert-ts');
                if(tsSpan) tsSpan.textContent = `[${timeStr}]`;
                return;
            }

            if (type === 'alert') {
                const entry = document.createElement('div');
                const safeId = (deviceId || 'unk') + '-' + ts;
                entry.className = 'alert-entry unacked';
                entry.id = 'alert-entry-' + safeId;
                entry.dataset.deviceId = deviceId || '';
                entry.dataset.ts = ts;
                entry.dataset.content = htmlContent;
                entry.innerHTML = `<span class="alert-ts">[${timeStr}]</span> <span class="alert-text">${htmlContent}</span><button class="ack-btn" onclick="ackAlert(this,'${deviceId || ''}','${safeId}')">✓ ACK</button>`;
                alertDiv.insertBefore(entry, alertDiv.firstChild);
            } else {
                const alertItem = document.createElement('div');
                alertItem.className = 'alert-item ' + type;
                alertItem.dataset.content = htmlContent;
                alertItem.innerHTML = `<span class="alert-ts">[${timeStr}]</span> ${htmlContent}`;
                alertDiv.insertBefore(alertItem, alertDiv.firstChild);
            }

            // Limit to 20 alerts
            while(alertDiv.children.length > 20) {
                alertDiv.removeChild(alertDiv.lastChild);
            }
            updateMobileAlertBadge();
        }

        function updateMobileAlertBadge() {
            const unackedCount = document.querySelectorAll('#alerts .alert-entry.unacked').length;
            const badge = document.getElementById('mobileAlertBadge');
            if (badge) {
                if (unackedCount > 0) {
                    badge.textContent = unackedCount;
                    badge.style.display = 'inline-block';
                } else {
                    badge.style.display = 'none';
                }
            }
        }

        function ackAlert(btn, deviceId, entryId) {
            const entry = document.getElementById('alert-entry-' + entryId);
            if (entry) {
                entry.classList.remove('unacked');
                entry.classList.add('acked');
            }
            btn.textContent = '\u2713 Acknowledged';
            btn.disabled = true;
            btn.style.background = '#444';
            updateMobileAlertBadge();
            fetch('/api/ack', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({device_id: deviceId, timestamp: entryId})
            }).catch(e => console.warn('ACK post failed', e));
        }

        // Re-announce unacked alerts every 60 seconds
        setInterval(() => {
            const unacked = document.querySelectorAll('.alert-entry.unacked');
            if (unacked.length > 0 && voiceEnabled) {
                speak(`Warning: ${unacked.length} unacknowledged alert${unacked.length > 1 ? 's' : ''} require attention.`);
            }
        }, 60000);
        function showToast(message, type="info") {
            const container = document.getElementById('toastContainer');
            if (!container) return;
            const toast = document.createElement('div');
            toast.style.background = '#14232d';
            toast.style.color = (type === 'alert' ? '#ff5050' : '#1ea7ff');
            toast.style.border = "1px solid " + (type === 'alert' ? '#ff5050' : '#1ea7ff');
            toast.style.padding = '12px 18px';
            toast.style.borderRadius = '6px';
            toast.style.boxShadow = '0 4px 12px rgba(0,0,0,0.5)';
            toast.style.fontSize = '12px';
            toast.style.fontWeight = 'bold';
            toast.style.opacity = '0';
            toast.style.transition = 'opacity 0.3s, transform 0.3s';
            toast.style.transform = 'translateY(-10px)';
            toast.textContent = message;
            
            container.appendChild(toast);
            
            setTimeout(() => {
                toast.style.opacity = '1';
                toast.style.transform = 'translateY(0)';
            }, 50);
            
            setTimeout(() => {
                toast.style.opacity = '0';
                toast.style.transform = 'translateY(-10px)';
                setTimeout(() => toast.remove(), 300);
            }, 5000);
        }

        function sendBroadcast() {
            const input = document.getElementById('broadcastInput');
            const message = input.value.trim();
            if (!message) return;
            
            fetch('/api/broadcast', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify({message: message, level: parseInt((document.getElementById('broadcastLevel') || {}).value || '1', 10)})
            })
            .then(res => res.json())
            .then(data => {
                if (data.status === 'ok') {
                    input.value = '';
                    showToast(data.nodes_sent ? 'Broadcast sent to dashboards and field nodes.' : 'Broadcast sent to dashboards (MQTT offline: nodes not reached).');
                } else {
                    showToast('Broadcast error: ' + data.message);   // no alert(): it would freeze the kiosk
                }
            })
            .catch(e => console.warn('Broadcast send failed', e));
        }

        function clearNodeBroadcast() {
            fetch('/api/broadcast/clear', { method: 'POST' })
                .then(res => res.json())
                .then(data => showToast(data.nodes_sent ? 'Message cleared from node screens.' : 'Could not reach the nodes (MQTT offline).'))
                .catch(e => console.warn('Broadcast clear failed', e));
        }

        let nodeHistory = {};

        function drawSparkline(containerId, values, color) {
            const el = document.getElementById(containerId);
            if (!el) return;
            if (values.length < 2) {
                el.innerHTML = '<span style="font-size:8px; color:#9fb8ab;">Waiting...</span>';
                return;
            }
            let min = Math.min(...values);
            let max = Math.max(...values);
            let range = max - min;
            let width = 100;
            let height = 24;
            let pts = [];
            for (let i = 0; i < values.length; i++) {
                let x = i * (width / (values.length - 1));
                let y = height - 2 - (range === 0 ? (height / 2) : ((values[i] - min) / range) * (height - 4));
                pts.push(x.toFixed(1) + ',' + y.toFixed(1));
            }
            let pointStr = pts.join(' ');
            el.innerHTML = '<svg width="' + width + '" height="' + height + '" style="display:inline-block; overflow:visible;"><polyline fill="none" stroke="' + color + '" stroke-width="1.5" points="' + pointStr + '" /></svg>';
        }

        let deviceSafeZoneTarget = {};
        let activeDeviceRoutes = {};

        function updateHeatmap(deviceId, lat, lon, riskScore) {
            if (!heatLayer) return;
            // Remove previous point for this device if exists
            heatPoints = heatPoints.filter(p => p[3] !== deviceId);
            
            if (riskScore > 50) {
                // Intensity ranges from 0.5 to 1.0 depending on riskScore (50 to 100)
                let intensity = 0.5 + ((riskScore - 50) / 50) * 0.5;
                let pt = [lat, lon, intensity, deviceId];
                heatPoints.push(pt);
            }
            
            heatLayer.setLatLngs(heatPoints.map(p => [p[0], p[1], p[2]]));
        }

        function updateGeofencing(deviceId, lat, lon, riskScore) {
            // Remove existing geofence circle
            if (geofenceCircles[deviceId]) {
                map.removeLayer(geofenceCircles[deviceId]);
                delete geofenceCircles[deviceId];
            }
            // Remove existing connector lines for this device
            if (geofenceConnectors[deviceId]) {
                geofenceConnectors[deviceId].forEach(line => map.removeLayer(line));
                delete geofenceConnectors[deviceId];
            }
            
            if (riskScore > 60) {
                // Create red pulsing geofence circle
                const circle = L.circle([lat, lon], {
                    radius: 300,
                    color: '#ff5050',
                    fillColor: '#ff3030',
                    fillOpacity: 0.15,
                    weight: 2,
                    dashArray: '6,4'
                }).addTo(map);
                geofenceCircles[deviceId] = circle;
                
                // Check proximity of emergency services
                geofenceConnectors[deviceId] = [];
                const incidentLatLng = L.latLng(lat, lon);
                
                EMERGENCY_SERVICES.forEach(es => {
                    const serviceLatLng = L.latLng(es.lat, es.lon);
                    const dist = incidentLatLng.distanceTo(serviceLatLng);
                    if (dist <= 300) {
                        const line = L.polyline([incidentLatLng, serviceLatLng], {
                            color: '#1ea7ff',
                            weight: 2,
                            dashArray: '4,4'
                        }).addTo(map)
                        .bindPopup('⚠️ <b>' + es.name + '</b> is within ' + Math.round(dist) + 'm of incident!');
                        
                        geofenceConnectors[deviceId].push(line);
                    }
                });
            }
        }

        function updateSafeZoneCapacity() {
            // Reset counts
            for (let id in safeZoneLoad) {
                safeZoneLoad[id] = 0;
            }
            
            // Count active routes to safe zones
            for (let deviceId in deviceSafeZoneTarget) {
                let szId = deviceSafeZoneTarget[deviceId];
                if (szId && safeZoneLoad[szId] !== undefined) {
                    if (routeLines[deviceId]) {
                        safeZoneLoad[szId]++;
                    }
                }
            }
            
            // Update circle colors and popups based on load
            for (let szId in safeZoneCircleMap) {
                let circle = safeZoneCircleMap[szId];
                let load = safeZoneLoad[szId] || 0;
                let color = '#00ff66';
                if (load >= 3) {
                    color = '#ff5050';
                } else if (load > 0) {
                    color = '#fa0';
                }
                
                circle.setStyle({
                    color: color,
                    fillColor: color
                });
                
                let sz = SAFE_ZONES.find(s => s.id === szId);
                if (sz) {
                    circle.bindPopup('<b>🟢 SAFE ZONE</b><br><b>Name:</b> ' + sz.name + '<br><b>Active Routes:</b> ' + load + ' nodes');
                }
            }
        }

        function clearRoute(deviceId) {
            if (routeLines[deviceId]) {
                map.removeLayer(routeLines[deviceId]);
                delete routeLines[deviceId];
            }
            if (routeLayerGroups[deviceId]) {
                map.removeLayer(routeLayerGroups[deviceId]);
                delete routeLayerGroups[deviceId];
            }
            if (deviceSafeZoneTarget[deviceId]) {
                delete deviceSafeZoneTarget[deviceId];
            }
            document.getElementById('turnPanel').style.display = 'none';
            updateSafeZoneCapacity();
        }

        function displayDirections(steps) {
            const stepsDiv = document.getElementById('turnSteps');
            stepsDiv.innerHTML = '';
            
            steps.forEach((step, idx) => {
                let icon = '↑';
                const modifier = (step.maneuver.modifier || '').toLowerCase();
                const type = (step.maneuver.type || '').toLowerCase();
                
                if (type === 'arrive') icon = '🏁';
                else if (modifier.includes('left')) icon = '↰';
                else if (modifier.includes('right')) icon = '↱';
                
                const distText = step.distance > 1000 ? (step.distance / 1000).toFixed(1) + ' km' : Math.round(step.distance) + ' m';
                const stepEl = document.createElement('div');
                stepEl.style.padding = '6px 0';
                stepEl.style.borderBottom = '1px solid #1c3a2b';
                stepEl.style.display = 'flex';
                stepEl.style.gap = '8px';
                stepEl.style.alignItems = 'center';
                stepEl.innerHTML = `<span style="font-size:14px; color:#00ff66;">${icon}</span>
                                    <div>
                                        <span style="display:block;">${step.name || 'Continue'}</span>
                                        <span style="font-size:9px; color:#a9c4b7;">${distText}</span>
                                    </div>`;
                stepsDiv.appendChild(stepEl);
            });
            
            document.getElementById('turnPanel').style.display = 'block';
        }

        // -- UI Logic & Leaflet Map --
        let map;
        let markers = {};
        let deviceData = {};
        let isPlaybackMode = false;
        let playbackLogs = [];
        let routeLines = {};
        let serviceMarkers = [];
        let heatLayer = null;
        let heatPoints = [];
        let geofenceCircles = {};
        let geofenceConnectors = {};
        let safeZoneLoad = {};
        let safeZoneCircleMap = {};
        let routeLayerGroups = {};
        
        const SAFE_ZONES = [
            {id: "Safe-Zone_TCGH", name: "Safe Zone - Taguig City General Hospital", lat: 14.5139, lon: 121.0728},
            {id: "Safe-Zone_Signal", name: "Safe Zone - Signal Village Evacuation Center", lat: 14.5152, lon: 121.0526},
            {id: "Safe-Zone_Lakeshore", name: "Safe Zone - Taguig Lakeshore Hall", lat: 14.5098, lon: 121.0735},
            {id: "Safe-Zone_Pinagsama", name: "Safe Zone - Pinagsama Evacuation Site", lat: 14.5220, lon: 121.0740},
            {id: "Safe-Zone_Alpha", name: "Safe Zone Alpha (North)", lat: 14.4721, lon: 121.0572},
            {id: "Safe-Zone_Beta", name: "Safe Zone Beta (South)", lat: 14.4641, lon: 121.0532}
        ];

        const EMERGENCY_SERVICES = [
            {name: "Taguig-Pateros District Hospital (TPDH)", type: "Hospital", lat: 14.5108, lon: 121.0342},
            {name: "Taguig City General Hospital (TCGH)", type: "Hospital", lat: 14.5139, lon: 121.0728},
            {name: "Medical Center Taguig", type: "Hospital", lat: 14.5360, lon: 121.0667},
            {name: "St. Luke's Medical Center - BGC", type: "Hospital", lat: 14.5546, lon: 121.0494},
            {name: "BFP Taguig Central Fire Station", type: "Fire Station", lat: 14.5269, lon: 121.0754},
            {name: "Taguig Fire Substation (Bagumbayan)", type: "Fire Station", lat: 14.4790, lon: 121.0610},
            {name: "BFP Bicutan Fire Substation", type: "Fire Station", lat: 14.4983, lon: 121.0456},
            {name: "Barangay Bagumbayan Evacuation Center", type: "Evacuation Center", lat: 14.4711, lon: 121.0542},
            {name: "Signal Village Evacuation Center", type: "Evacuation Center", lat: 14.5152, lon: 121.0526},
            {name: "Hagonoy Sports Complex Evacuation Center", type: "Evacuation Center", lat: 14.5115, lon: 121.0645},
            {name: "Taguig Lakeshore Hall Evacuation Site", type: "Evacuation Center", lat: 14.5098, lon: 121.0735}
        ];

        window.addEventListener('load', function() {
            let savedState = { lat: 14.520595, lng: 121.073539, zoom: 16, baseMap: "Google Hybrid" };
            try { 
                const savedStr = localStorage.getItem('vers_map_state');
                if (savedStr) {
                    const parsed = JSON.parse(savedStr);
                    if (parsed && parsed.lat && parsed.lat > 14.49) {
                        savedState = parsed;
                    }
                }
            } catch (e) {}

            map = L.map('map', { preferCanvas: true }).setView([savedState.lat, savedState.lng], savedState.zoom);
            
            const googleDarkRoads = L.tileLayer('https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}', {
                attribution: '&copy; Google Maps (Dark Roads)',
                className: 'google-dark-tiles',
                maxZoom: 20
            });
            const googleSatellite = L.tileLayer('https://mt1.google.com/vt/lyrs=s&x={x}&y={y}&z={z}', {
                attribution: '&copy; Google Maps (Satellite)',
                maxZoom: 20
            });
            const googleHybrid = L.tileLayer('/tiles/hybrid/{z}/{x}/{y}.jpg', {  // cached on the Pi (see hybrid_tile)
                attribution: '&copy; Google Maps (Hybrid)',
                maxZoom: 20
            });
            const googleStandardRoads = L.tileLayer('https://mt1.google.com/vt/lyrs=m&x={x}&y={y}&z={z}', {
                attribution: '&copy; Google Maps (Standard Light)',
                maxZoom: 20
            });
            const googleDarkTerrain = L.tileLayer('https://mt1.google.com/vt/lyrs=p&x={x}&y={y}&z={z}', {
                attribution: '&copy; Google Maps (Dark Terrain)',
                className: 'google-dark-tiles',
                maxZoom: 20
            });
            const darkMatter = L.tileLayer('https://{s}.basemaps.cartocdn.com/dark_all/{z}/{x}/{y}{r}.png', {
                attribution: '&copy; CartoDB Dark Matter',
                maxZoom: 20
            });
            const osmStandard = L.tileLayer('https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png', {
                attribution: '&copy; OpenStreetMap',
                maxZoom: 19
            });
            const localOfflineRoads = L.tileLayer('/static/tiles/{z}/{x}/{y}.png', {
                attribution: '&copy; Offline Google Maps (Dark Backup)',
                className: 'google-dark-tiles',
                minZoom: 12,
                maxZoom: 17
            });
            
            const rainLayer = L.tileLayer('', {
                attribution: '&copy; RainViewer',
                opacity: 0.6,
                maxZoom: 20,
                maxNativeZoom: 7
            });

            heatLayer = L.heatLayer([], {radius:25, blur:15, maxZoom:17, gradient:{0.4:'blue',0.6:'yellow',0.8:'orange',1.0:'red'}});
            const elevationLayer = L.tileLayer('https://{s}.tile.opentopomap.org/{z}/{x}/{y}.png', { maxZoom: 17, attribution: '&copy; OpenTopoMap' });

            const baseMaps = {
                "Google Dark Roads": googleDarkRoads,
                "Google Satellite": googleSatellite,
                "Google Hybrid": googleHybrid,
                "Google Standard (Light)": googleStandardRoads,
                "Google Terrain (Dark)": googleDarkTerrain,
                "Dark Mode (CartoDB)": darkMatter,
                "OpenStreetMap": osmStandard,
                "⛰️ Elevation (OpenTopoMap)": elevationLayer,
                "Offline Backup (Taguig)": localOfflineRoads
            };

            if (!localStorage.getItem('vers_hybrid_default_v1')) { savedState.baseMap = 'Google Hybrid'; localStorage.setItem('vers_hybrid_default_v1', '1'); }
            const selectedBaseMap = baseMaps[savedState.baseMap] || googleHybrid;
            selectedBaseMap.addTo(map);

            const overlayMaps = {
                "🌧️ Rain Radar": rainLayer,
                "🔥 Incident Heat": heatLayer
            };

            const owmKey = (typeof window.OWM_API_KEY !== 'undefined' && window.OWM_API_KEY && window.OWM_API_KEY !== "__OWM_API_KEY__") ? window.OWM_API_KEY.trim() : "";
            if (owmKey) {
                overlayMaps["💨 Wind Vectors"] = L.tileLayer(`https://tile.openweathermap.org/map/wind_new/{z}/{x}/{y}.png?appid=${owmKey}`, { opacity: 0.6, attribution: '&copy; OpenWeatherMap' });
                overlayMaps["☁️ Cloud Cover"] = L.tileLayer(`https://tile.openweathermap.org/map/clouds_new/{z}/{x}/{y}.png?appid=${owmKey}`, { opacity: 0.6, attribution: '&copy; OpenWeatherMap' });
            }

            const parCoords = [ [5, 115], [15, 115], [21, 120], [25, 120], [25, 135], [5, 135] ];
            const parLayer = L.polygon(parCoords, {color: '#4287f5', weight: 2, fillOpacity: 0.05, dashArray: '5, 10'}).bindTooltip('Philippine Area of Responsibility (PAR)', {sticky: true});
            overlayMaps["🇵🇭 PAR Boundary"] = parLayer;

            const cycloneLayer = L.layerGroup();
            cycloneLayer.addTo(map);
            overlayMaps["🌀 Cyclones & Rainfall Warnings"] = cycloneLayer;

            const animatedWindLayer = L.layerGroup();
            overlayMaps["💨 Animated Wind"] = animatedWindLayer;

            const floodLayer = L.layerGroup();
            L.polygon([[14.465, 121.050], [14.465, 121.062], [14.475, 121.062], [14.475, 121.050]], {color: 'red', fillColor: 'red', fillOpacity: 0.25}).bindPopup('<b>Barangay Bagumbayan</b><br>Risk: HIGH (Lakeshore)').addTo(floodLayer);
            L.polygon([[14.493, 121.040], [14.493, 121.055], [14.503, 121.055], [14.503, 121.040]], {color: 'orange', fillColor: 'orange', fillOpacity: 0.2}).bindPopup('<b>Lower Bicutan</b><br>Risk: MODERATE').addTo(floodLayer);
            L.polygon([[14.505, 121.060], [14.505, 121.075], [14.515, 121.075], [14.515, 121.060]], {color: 'red', fillColor: 'red', fillOpacity: 0.25}).bindPopup('<b>Hagonoy</b><br>Risk: HIGH (Near Lake)').addTo(floodLayer);
            L.polygon([[14.510, 121.048], [14.510, 121.058], [14.520, 121.058], [14.520, 121.048]], {color: 'orange', fillColor: 'orange', fillOpacity: 0.2}).bindPopup('<b>Signal Village</b><br>Risk: MODERATE').addTo(floodLayer);
            overlayMaps["🌊 Flood Susceptibility"] = floodLayer;

            // ==========================================
            // PUBLIC REPORTS MAPPING & VERIFICATION
            // ==========================================
            const publicReportsLayer = L.layerGroup();
            publicReportsLayer.addTo(map);
            overlayMaps["📱 Public Reports"] = publicReportsLayer;

            window.publicReportMarkers = {};
            window.allPublicReports = [];

            const REPORT_EMOJIS = {
                'Fire': '🔥', 'Earthquake Damage': '🏚️', 'Landslide': '⛰️',
                'Collapsed Bridge': '🌉', 'Flood': '🌊', 'Road Blocked': '🚧',
                'Structural Damage': '🏢', 'Stranded Persons': '🆘',
                'Fallen Tree': '🌳', 'Power Outage': '⚡', 'Other': '⚠️'
            };

            const REPORT_COLORS = {
                'Fire': '#ff3838', 'Earthquake Damage': '#e67e22', 'Landslide': '#964B00',
                'Collapsed Bridge': '#e74c3c', 'Flood': '#1ea7ff', 'Road Blocked': '#f39c12',
                'Structural Damage': '#c0392b', 'Stranded Persons': '#ff5050',
                'Fallen Tree': '#2ecc71', 'Power Outage': '#f1c40f', 'Other': '#62c4ff'
            };

            function createReportIcon(report) {
                const emoji = REPORT_EMOJIS[report.report_type] || '⚠️';
                const isVerified = (report.status === 'verified');
                const borderColor = isVerified ? '#00ff66' : '#ff4757';
                const shadowColor = isVerified ? 'rgba(0, 255, 102, 0.8)' : 'rgba(255, 71, 87, 0.8)';
                const badgeSymbol = isVerified ? '✓' : '!';
                const badgeBg = isVerified ? '#00ff66' : '#ff4757';
                const badgeColor = isVerified ? '#000' : '#fff';
                const pulseClass = isVerified ? '' : 'unverified-pulse';

                const html = `
                    <div class="report-marker-wrapper ${pulseClass}" style="position:relative; width:34px; height:34px; background:rgba(15,23,42,0.95); border-radius:50%; border:2px solid ${borderColor}; box-shadow:0 0 12px ${shadowColor}; display:flex; align-items:center; justify-content:center; font-size:18px; cursor:pointer;">
                        ${emoji}
                        <span style="position:absolute; bottom:-3px; right:-3px; background:${badgeBg}; color:${badgeColor}; font-size:10px; font-weight:900; border-radius:50%; width:14px; height:14px; display:flex; align-items:center; justify-content:center; box-shadow:0 0 4px ${badgeBg}; line-height:1;">${badgeSymbol}</span>
                    </div>
                `;
                return L.divIcon({
                    html: html,
                    className: 'custom-report-pin',
                    iconSize: [34, 34],
                    iconAnchor: [17, 17],
                    popupAnchor: [0, -18]
                });
            }

            function buildReportPopupHtml(report) {
                const emoji = REPORT_EMOJIS[report.report_type] || '⚠️';
                const color = REPORT_COLORS[report.report_type] || '#1ea7ff';
                const isVerified = (report.status === 'verified');
                const timeStr = report.timestamp ? new Date(report.timestamp).toLocaleString() : 'Just now';
                
                let photoHtml = '';
                if (report.image_path) {
                    photoHtml = `
                        <div style="margin:8px 0; text-align:center;">
                            <a href="${report.image_path}" target="_blank">
                                <img src="${report.image_path}" style="max-width:100%; max-height:150px; border-radius:6px; border:1px solid #475569; object-fit:cover;" alt="Evidence">
                            </a>
                        </div>
                    `;
                }

                let adminActions = '';
                if (typeof IS_OPERATOR !== 'undefined' && IS_OPERATOR) {
                    if (!isVerified) {
                        adminActions = `
                            <div style="margin-top:10px; display:flex; gap:6px;">
                                <button onclick="verifyReport(${report.id})" style="flex:1; background:#00ff66; color:#000; border:none; border-radius:5px; padding:6px 8px; font-size:11px; font-weight:700; cursor:pointer;">✅ Verify Hazard</button>
                                <button onclick="dismissReport(${report.id})" style="background:#475569; color:#fff; border:none; border-radius:5px; padding:6px 8px; font-size:11px; cursor:pointer;">❌ Dismiss</button>
                            </div>
                        `;
                    } else {
                        adminActions = `
                            <div style="margin-top:10px; display:flex; justify-content:space-between; align-items:center;">
                                <span style="color:#00ff66; font-size:11px; font-weight:700;">✓ Confirmed Hazard</span>
                                <button onclick="dismissReport(${report.id})" style="background:#334155; color:#a9c4b7; border:none; border-radius:4px; padding:3px 8px; font-size:10px; cursor:pointer;">Archive</button>
                            </div>
                        `;
                    }
                }

                return `
                    <div style="font-family:sans-serif; color:#f1f5f9; min-width:240px; max-width:300px;">
                        <div style="display:flex; justify-content:space-between; align-items:center; margin-bottom:6px;">
                            <strong style="font-size:14px; color:${color};">${emoji} ${escapeVersHtml(report.report_type)}</strong>
                            <span style="font-size:10px; font-weight:800; padding:2px 6px; border-radius:4px; color:${isVerified ? '#000' : '#fff'}; background:${isVerified ? '#00ff66' : '#ff4757'};">
                                ${isVerified ? 'VERIFIED' : 'PENDING'}
                            </span>
                        </div>
                        <div style="font-size:13px; color:#e2e8f0; margin:6px 0; line-height:1.4;">${escapeVersHtml(report.description)}</div>
                        ${photoHtml}
                        <div style="font-size:11px; color:#a9c4b7; border-top:1px solid #334155; padding-top:6px; margin-top:6px; line-height:1.5;">
                            <div><b>Reporter:</b> ${escapeVersHtml(report.reporter_name || 'Anonymous Citizen')}</div>
                            <div><b>Time:</b> ${timeStr}</div>
                            <div><b>GPS:</b> ${Number(report.lat).toFixed(4)}, ${Number(report.lon).toFixed(4)}</div>
                        </div>
                        ${adminActions}
                    </div>
                `;
            }

            function renderPublicReport(report) {
                if (!report.lat || !report.lon || (report.lat === 0 && report.lon === 0)) return;
                if (report.status === 'dismissed') {
                    if (window.publicReportMarkers[report.id]) {
                        publicReportsLayer.removeLayer(window.publicReportMarkers[report.id]);
                        delete window.publicReportMarkers[report.id];
                    }
                    return;
                }

                if (window.publicReportMarkers[report.id]) {
                    publicReportsLayer.removeLayer(window.publicReportMarkers[report.id]);
                    delete window.publicReportMarkers[report.id];
                }

                const marker = L.marker([report.lat, report.lon], {
                    icon: createReportIcon(report),
                    title: `${escapeVersHtml(report.report_type)}: ${report.description}`
                }).addTo(publicReportsLayer);

                marker.bindPopup(buildReportPopupHtml(report));
                window.publicReportMarkers[report.id] = marker;
            }

            function fetchPublicReports() {
                fetch('/api/reports')
                    .then(res => res.json())
                    .then(data => {
                        if (data && Array.isArray(data.data)) {
                            window.allPublicReports = data.data;
                            publicReportsLayer.clearLayers();
                            window.publicReportMarkers = {};
                            data.data.forEach(renderPublicReport);
                            if (typeof renderReportsInbox === 'function') {
                                renderReportsInbox(data.data);
                            }
                        }
                    })
                    .catch(e => console.warn('Public reports fetch error:', e));
            }
            fetchPublicReports();
            setInterval(fetchPublicReports, 60 * 1000);

            // Locate report on map from inbox
            window.locatePublicReport = function(id) {
                const marker = window.publicReportMarkers[id];
                if (marker) {
                    if (!map.hasLayer(publicReportsLayer)) {
                        map.addLayer(publicReportsLayer);
                    }
                    map.flyTo(marker.getLatLng(), 16, { duration: 1.0 });
                    setTimeout(() => marker.openPopup(), 1100);
                    
                    // Ripple highlight effect
                    const ripple = L.circleMarker(marker.getLatLng(), {
                        radius: 8,
                        color: '#00ff66',
                        fillColor: '#00ff66',
                        fillOpacity: 0.6,
                        weight: 2
                    }).addTo(map);
                    let r = 8;
                    const rippleTimer = setInterval(() => {
                        r += 5;
                        ripple.setRadius(r);
                        ripple.setStyle({ fillOpacity: Math.max(0, 0.6 - (r/50)) });
                        if (r > 50) {
                            clearInterval(rippleTimer);
                            map.removeLayer(ripple);
                        }
                    }, 50);
                } else {
                    alert('Report coordinates not found on map.');
                }
            };

            // Admin Verify function
            window.verifyReport = function(id) {
                fetch(`/api/reports/${id}/verify`, { method: 'POST' })
                    .then(r => r.json())
                    .then(data => {
                        if (data.status === 'ok') {
                            if (typeof showToast === 'function') showToast(`✅ Incident #${id} Verified!`);
                            fetchPublicReports();
                            if (typeof loadStats === 'function') loadStats();
                        } else {
                            alert('Verification failed: ' + (data.message || 'Error'));
                        }
                    })
                    .catch(err => alert('Verification error: ' + err));
            };

            // Admin Dismiss function
            window.dismissReport = function(id) {
                if (!confirm(`Are you sure you want to dismiss report #${id}?`)) return;
                fetch(`/api/reports/${id}/dismiss`, { method: 'POST' })
                    .then(r => r.json())
                    .then(data => {
                        if (data.status === 'ok') {
                            if (typeof showToast === 'function') showToast(`Incident #${id} dismissed.`);
                            if (window.publicReportMarkers[id]) {
                                publicReportsLayer.removeLayer(window.publicReportMarkers[id]);
                                delete window.publicReportMarkers[id];
                            }
                            fetchPublicReports();
                            if (typeof loadStats === 'function') loadStats();
                        }
                    })
                    .catch(err => alert('Dismiss error: ' + err));
            };

            socket.on('new_public_report', (data) => {
                renderPublicReport(data);
                if (typeof showToast === 'function') {
                    showToast(`🚨 New Public Report: ${data.report_type}!`);
                }
                if (typeof loadStats === 'function') loadStats();
            });

            socket.on('report_status_updated', (data) => {
                fetchPublicReports();
                if (typeof loadStats === 'function') loadStats();
            });

            // --- HazardHunterPH Feature ---
            let hazardModeActive = false;
            let hazardMarker = null;
            let hazardCircle = null;
            
            const PH_VOLCANOES = [
                {name: "Taal Volcano", lat: 14.0113, lon: 120.9977, type: "Active"},
                {name: "Mount Mayon", lat: 13.2548, lon: 123.6861, type: "Active"},
                {name: "Mount Pinatubo", lat: 15.1432, lon: 120.3500, type: "Active"},
                {name: "Mount Kanlaon", lat: 10.4116, lon: 123.1328, type: "Active"}
            ];
            
            const WEST_VALLEY_FAULT = [
                [14.7333, 121.1000], [14.6333, 121.0833], [14.5500, 121.0500],
                [14.4833, 121.0500], [14.4000, 121.0333], [14.2333, 121.0500]
            ];

            // Fault lines: GEM Global Active Faults Database, Philippines catalogue + plate boundaries.
            let FAULT_LINES = [];   // [{name, slip, kind, pts:[[lat,lng],...]}]
            const faultLayer = L.geoJSON(null, {
                style: f => f.properties.kind === 'plate'
                    ? { color: '#c77dff', weight: 2.5, opacity: 0.85, dashArray: '2, 6' }
                    : { color: '#ff3b3b', weight: 2.5, opacity: 0.9, dashArray: '10, 6' },
                onEachFeature: (f, layer) => {
                    const faultInfo = `<b>${f.properties.name}</b>${f.properties.slip ? '<br>' + f.properties.slip : ''}<br><span style="font-size:11px;color:#9fb">${f.properties.src}</span>`;
                    layer.bindTooltip(faultInfo, { sticky: true });
                    layer.bindPopup(faultInfo);   // tap on touch screens
                }
            });
            fetch('/static/faults_ph.geojson?v=1').then(r => r.json()).then(fc => {
                faultLayer.addData(fc);
                fc.features.forEach(f => f.geometry.coordinates.forEach(line =>
                    FAULT_LINES.push({ name: f.properties.name, kind: f.properties.kind, pts: line.map(c => [c[1], c[0]]) })));
            }).catch(e => console.log('Fault lines load error', e));
            overlayMaps["〰️ Fault Lines (PH)"] = faultLayer;
            function nearestFault(latlng, kind) {
                // Distance to the closest segment, on a local flat projection (good to well under 1% here).
                let best = { d: Infinity, name: '' };
                const k = Math.cos(latlng.lat * Math.PI / 180) * 111.32, kl = 110.57;
                FAULT_LINES.forEach(fl => {
                    if (kind && fl.kind !== kind) return;
                    for (let i = 0; i < fl.pts.length - 1; i++) {
                        const ax = (fl.pts[i][1] - latlng.lng) * k, ay = (fl.pts[i][0] - latlng.lat) * kl;
                        const bx = (fl.pts[i + 1][1] - latlng.lng) * k, by = (fl.pts[i + 1][0] - latlng.lat) * kl;
                        const dx = bx - ax, dy = by - ay, L2 = dx * dx + dy * dy;
                        const t = L2 ? Math.max(0, Math.min(1, -(ax * dx + ay * dy) / L2)) : 0;
                        const d = Math.hypot(ax + t * dx, ay + t * dy);
                        if (d < best.d) best = { d, name: fl.name };
                    }
                });
                return best;
            }
            
            const volcanoLayer = L.layerGroup();
            PH_VOLCANOES.forEach(v => {
                L.marker([v.lat, v.lon], {
                    icon: L.divIcon({className: 'custom-div-icon', html: '<div style="font-size:20px;">🌋</div>', iconSize: [24,24]})
                }).bindTooltip(`${v.name} (${v.type})`, {sticky: true}).addTo(volcanoLayer);
            });
            overlayMaps["🌋 Active Volcanoes"] = volcanoLayer;

            window.toggleHazardHunter = function() {
                hazardModeActive = !hazardModeActive;
                const btn = document.getElementById('hazardHunterBtn');
                if(hazardModeActive) {
                    btn.classList.add('is-active');
                    document.getElementById('map').style.cursor = 'crosshair';
                    showToast('Hazard check is on. Tap the map to assess a spot.');
                } else {
                    btn.classList.remove('is-active');
                    document.getElementById('map').style.cursor = '';
                    if(hazardMarker) map.removeLayer(hazardMarker);
                    if(hazardCircle) map.removeLayer(hazardCircle);
                    showToast('Hazard check is off.');
                }
            };

            map.on('click', function(e) {
                if(!hazardModeActive) return;
                
                if(hazardMarker) map.removeLayer(hazardMarker);
                if(hazardCircle) map.removeLayer(hazardCircle);
                
                const nf = nearestFault(e.latlng, 'fault');
                const minFaultDist = nf.d * 1000;
                
                let minVolcDist = Infinity;
                let nearestVolc = "";
                PH_VOLCANOES.forEach(v => {
                    const d = map.distance(e.latlng, L.latLng(v.lat, v.lon));
                    if(d < minVolcDist) {
                        minVolcDist = d;
                        nearestVolc = v.name;
                    }
                });

                const faultKm = (minFaultDist / 1000).toFixed(2);
                const volcKm = (minVolcDist / 1000).toFixed(2);
                
                let faultRisk = faultKm < 5 ? '<span style="color:#f44;font-weight:bold;">HIGH RISK</span>' : '<span style="color:#00ff66;">SAFE</span>';
                let volcRisk = volcKm < 20 ? '<span style="color:#f44;font-weight:bold;">HIGH RISK</span>' : (volcKm < 50 ? '<span style="color:#fa0;font-weight:bold;">ASHFALL RISK</span>' : '<span style="color:#00ff66;">SAFE</span>');

                hazardCircle = L.circle(e.latlng, {radius: 5000, color: '#f44', fillOpacity: 0.1, dashArray: '5,10'}).addTo(map);
                hazardMarker = L.marker(e.latlng).addTo(map)
                    .bindPopup(`
                        <div style="font-family:monospace; font-size:12px; width:220px;">
                            <h3 style="color:#1ea7ff; margin-bottom:8px; border-bottom:1px solid #1ea7ff; padding-bottom:4px;">🎯 Hazard Assessment</h3>
                            <strong>Location:</strong> ${e.latlng.lat.toFixed(4)}, ${e.latlng.lng.toFixed(4)}<br><br>
                            <strong>〰️ Nearest Active Fault:</strong><br>
                            ${nf.name || 'Fault data loading'}: ${faultKm} km<br>
                            Risk: ${faultRisk}<br><br>
                            <strong>🌋 Nearest Volcano:</strong><br>
                            ${nearestVolc}: ${volcKm} km<br>
                            Risk: ${volcRisk}<br><br>
                            <i style="color:#888;font-size:12px;">Generated via HazardHunter Protocol</i>
                        </div>
                    `).openPopup();
            });

            // Big click-to-open layer picker (the stock hover control was too small to hit).
            const LayersButton = L.Control.extend({
                options: { position: 'topright' },
                onAdd: function() {
                    const btn = L.DomUtil.create('button', 'vers-layers-btn');
                    btn.type = 'button';
                    btn.innerHTML = 'Map layers';
                    btn.setAttribute('aria-expanded', 'false');
                    L.DomEvent.disableClickPropagation(btn);
                    L.DomEvent.on(btn, 'click', function(ev) { L.DomEvent.preventDefault(ev); toggleLayersPanel(); });
                    return btn;
                }
            });
            const layersButton = new LayersButton().addTo(map);
            const layersCtl = L.control.layers(baseMaps, overlayMaps, { collapsed: false, position: 'topright' }).addTo(map);
            const layersPanel = layersCtl.getContainer();
            layersPanel.classList.add('vers-layers');
            L.DomEvent.disableScrollPropagation(layersPanel);
            function toggleLayersPanel(force) {
                const open = typeof force === 'boolean' ? force : !layersPanel.classList.contains('open');
                layersPanel.classList.toggle('open', open);
                const b = layersButton.getContainer();
                b.classList.toggle('active', open);
                b.setAttribute('aria-expanded', String(open));
                b.innerHTML = open ? 'Close layers' : 'Map layers';
            }
            document.addEventListener('keydown', function(ev) { if (ev.key === 'Escape') toggleLayersPanel(false); });

            function saveMapState() {
                const center = map.getCenter();
                let activeBase = savedState.baseMap;
                localStorage.setItem('vers_map_state', JSON.stringify({
                    lat: center.lat,
                    lng: center.lng,
                    zoom: map.getZoom(),
                    baseMap: activeBase
                }));
            }
            map.on('moveend', saveMapState);
            map.on('zoomend', saveMapState);
            map.on('baselayerchange', function(e) {
                savedState.baseMap = e.name;
                saveMapState();
            });

            const drawnItems = new L.FeatureGroup();
            map.addLayer(drawnItems);
            const drawControl = new L.Control.Draw({
                edit: { featureGroup: drawnItems },
                draw: { polygon: true, polyline: false, rectangle: false, circle: false, marker: false, circlemarker: false }
            });
            map.addControl(drawControl);

            map.on(L.Draw.Event.CREATED, function (event) {
                const layer = event.layer;
                const name = prompt("Enter a name for this Geo-Fence zone:");
                if (!name) return;
                
                layer.setStyle({ color: 'red', fillColor: 'red', fillOpacity: 0.2 });
                layer.bindTooltip(name);
                drawnItems.addLayer(layer);
                const coords = layer.getLatLngs()[0].map(ll => [ll.lat, ll.lng]);
                
                fetch('/api/geofence', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ name: name, coordinates: coords })
                })
                .then(res => res.json())
                .then(data => {
                    layer.geofenceId = data.id || Date.now();
                    bindGeofencePopup(layer, name, layer.geofenceId);
                    showToast('Geofence saved');
                });
            });

            function bindGeofencePopup(layer, name, id) {
                const popupContent = document.createElement('div');
                popupContent.innerHTML = `<b>${name}</b><br><button style="background:#f44;color:#fff;border:none;padding:2px 6px;margin-top:4px;cursor:pointer;">Delete</button>`;
                popupContent.querySelector('button').onclick = () => {
                    fetch(`/api/geofence/${id}`, { method: 'DELETE' }).then(() => {
                        drawnItems.removeLayer(layer);
                        showToast('Geofence deleted');
                    });
                };
                layer.bindPopup(popupContent);
            }

            fetch('/api/geofences')
                .then(res => res.json())
                .then(data => {
                    if (data && Array.isArray(data.data)) {
                        data.data.forEach(gf => {
                            const polygon = L.polygon(gf.coordinates, { color: 'red', fillColor: 'red', fillOpacity: 0.2 });
                            polygon.bindTooltip(gf.name);
                            polygon.geofenceId = gf.id;
                            bindGeofencePopup(polygon, gf.name, gf.id);
                            drawnItems.addLayer(polygon);
                        });
                    }
                })
                .catch(e => console.warn('No geofences found'));

            // Fetch dynamic animated wind data
            fetch('https://onaci.github.io/leaflet-velocity/wind-global.json')
                .then(r => r.json())
                .then(data => {
                    const velocityLayer = L.velocityLayer({
                        displayValues: true,
                        displayOptions: {
                            velocityType: 'Global Wind',
                            position: 'bottomleft',
                            emptyString: 'No wind data',
                            displayPosition: 'bottomleft',
                            displayEmptyString: 'No wind data'
                        },
                        data: data,
                        maxVelocity: 15,
                        velocityScale: 0.005,
                        colorScale: ["#1ea7ff", "#00ff66", "#fa0", "#ff5050"]
                    });
                    velocityLayer.addTo(animatedWindLayer);
                }).catch(e => console.log('Wind animation error', e));

            // Fetch dynamic layer data
            fetch('https://api.rainviewer.com/public/weather-maps.json')
                .then(r => r.json())
                .then(d => {
                    if(d && d.radar && d.radar.past && d.radar.past.length > 0) {
                        const path = d.radar.past[d.radar.past.length - 1].path;
                        rainLayer.options.maxNativeZoom = 7;
                        rainLayer.setUrl(`https://tilecache.rainviewer.com${path}/512/{z}/{x}/{y}/2/1_1.png`);
                    }
                }).catch(e => console.log('Rain radar error', e));


            let lastWarningsDataStr = "";
            function renderWarnings(data) {
                const dataStr = JSON.stringify(data);
                if (dataStr === lastWarningsDataStr) return;
                lastWarningsDataStr = dataStr;
                
                const monList = document.getElementById('monitoringList');
                monList.innerHTML = '';
                let hasData = false;
                cycloneLayer.clearLayers();
                
                const gdacsData = data.gdacs || {features: []};
                const pagasaData = data.pagasa || {features: []};
                
                // Process GDACS Cyclones with Rainfall & Wind Shading
                if(gdacsData.features && gdacsData.features.length > 0) {
                    hasData = true;
                    
                    // Render paths and cones with dynamic Rainfall Advisory & Warning Shading
                    L.geoJSON(gdacsData, {
                        style: function(feature) {
                            const p = feature.properties || {};
                            const level = (p.alertlevel || p.episodealertlevel || '').toLowerCase();
                            const severity = p.severitydata?.severity || 0;
                            const cls = (p.Class || '').toLowerCase();

                            // Rainfall & Cyclone gradient classification
                            let strokeColor = '#00ff66';
                            let fillColor = '#00ff66';
                            let fillOpacity = 0.20;
                            let dashArray = '4, 4';
                            let weight = 2;

                            if (level === 'red' || severity >= 118 || cls.includes('64kt') || cls.includes('red')) {
                                // Red: Severe Cyclone Core / Torrential Rainfall Warning (>30 mm/h)
                                strokeColor = '#ff3838';
                                fillColor = '#ff3838';
                                fillOpacity = 0.38;
                                dashArray = '6, 3';
                                weight = 3;
                            } else if (level === 'orange' || (severity >= 88 && severity < 118) || cls.includes('50kt') || cls.includes('orange')) {
                                // Orange: Intense Rainbands & High Rainfall Warning (15-30 mm/h)
                                strokeColor = '#ffa502';
                                fillColor = '#ffa502';
                                fillOpacity = 0.28;
                                dashArray = '5, 5';
                                weight = 2.5;
                            } else if (level === 'yellow' || (severity >= 62 && severity < 88) || cls.includes('34kt') || cls.includes('yellow')) {
                                // Yellow: Moderate-to-Heavy Rainfall Advisory (7.5-15 mm/h)
                                strokeColor = '#ffd32a';
                                fillColor = '#ffd32a';
                                fillOpacity = 0.22;
                                dashArray = '4, 6';
                                weight = 2;
                            } else {
                                // Green/Cyan: Monitored Track & Distant Gale Perimeter
                                strokeColor = '#1ea7ff';
                                fillColor = '#1ea7ff';
                                fillOpacity = 0.16;
                                dashArray = '2, 6';
                                weight = 1.5;
                            }

                            return {
                                color: strokeColor,
                                fillColor: fillColor,
                                fillOpacity: fillOpacity,
                                weight: weight,
                                dashArray: dashArray
                            };
                        },
                        pointToLayer: function (feature, latlng) {
                            const tcIcon = L.divIcon({ className: 'cyclone-icon', html: '<div style="font-size: 26px; text-shadow: 0 0 8px #ff5050; animation: spin-slow 4s linear infinite;">🌀</div>', iconSize: [32, 32], iconAnchor: [16, 16] });
                            return L.marker(latlng, {icon: tcIcon})
                                .bindPopup(`
                                    <div style="font-family: var(--font-main, sans-serif); min-width: 210px;">
                                        <div style="font-size: 14px; font-weight: 700; color: #fff; margin-bottom: 4px;">🌀 ${feature.properties.name}</div>
                                        <div style="font-size: 12px; margin-bottom: 4px;"><strong>Alert Level:</strong> <span style="color:${feature.properties.alertlevel === 'Red' ? '#ff3838' : (feature.properties.alertlevel === 'Orange' ? '#ffa502' : '#00ff66')}; font-weight:bold;">${feature.properties.alertlevel}</span></div>
                                        <div style="font-size: 11px; color: #b5cfc2; margin-bottom: 6px;"><i>${feature.properties.htmldescription}</i></div>
                                        ${feature.properties.url?.report ? `<a href="${feature.properties.url.report}" target="_blank" style="color: #1ea7ff; font-size: 12px; font-weight: 600; text-decoration: none;">📄 View GDACS Report &rarr;</a>` : ''}
                                    </div>
                                `);
                        },
                        onEachFeature: function(feature, layer) {
                            if (feature.geometry && feature.geometry.type !== 'Point') {
                                const p = feature.properties || {};
                                const level = p.alertlevel || p.episodealertlevel || 'Monitored';
                                const rainAdvisory = level === 'Red' ? '🔴 Torrential Rainfall Warning (>30 mm/h) - High Flooding Risk' :
                                                     (level === 'Orange' ? '🟠 Intense Rainfall Warning (15-30 mm/h) - Flooding Threat' :
                                                     (level === 'Yellow' ? '🟡 Heavy Rainfall Advisory (7.5-15 mm/h) - Flooding Possible' : '🟢 Moderate Rainfall / Rainband Zone'));
                                
                                layer.bindPopup(`
                                    <div style="font-family: var(--font-main, sans-serif); min-width: 220px;">
                                        <div style="font-size: 13px; font-weight: 700; color: #fff; margin-bottom: 4px;">🌀 ${p.name || 'Tropical Cyclone Rainband / Cone'}</div>
                                        <div style="font-size: 12px; margin-bottom: 4px;"><strong>Rainfall Status:</strong> <span style="font-weight: bold; color: ${level === 'Red' ? '#ff3838' : (level === 'Orange' ? '#ffa502' : '#00ff66')};">${rainAdvisory}</span></div>
                                        <div style="font-size: 12px; color: #b5cfc2; margin-bottom: 4px;"><strong>Wind Severity:</strong> ${p.severitydata?.severitytext || level}</div>
                                        <div style="font-size: 11px; color: #a9c4b7; line-height: 1.4; margin-bottom: 6px;">${p.htmldescription || p.description || ''}</div>
                                        ${p.url?.report ? `<a href="${p.url.report}" target="_blank" style="color: #1ea7ff; font-size: 12px; font-weight: 600; text-decoration: none;">📄 Full GDACS Bulletin &rarr;</a>` : ''}
                                    </div>
                                `);
                            }
                        }
                    }).addTo(cycloneLayer);

                    // Manually ensure icon and sidebar entry exist for each unique storm
                    let processedStorms = new Set();
                    
                    gdacsData.features.forEach(f => {
                        const name = f.properties.name;
                        if(!processedStorms.has(name)) {
                            processedStorms.add(name);
                            
                            // If it wasn't a point, the geoJSON didn't render an icon. Let's add one at the first coordinate.
                            if(f.geometry && f.geometry.type !== 'Point') {
                                let coords = f.geometry.type === 'Polygon' || f.geometry.type === 'MultiLineString' ? f.geometry.coordinates[0][0] : (f.geometry.type === 'MultiPolygon' ? f.geometry.coordinates[0][0][0] : f.geometry.coordinates[0]);
                                if (Array.isArray(coords) && coords.length >= 2) {
                                    while (Array.isArray(coords[0])) { coords = coords[0]; }
                                    const lat = coords[1];
                                    const lon = coords[0];
                                    if (lat && lon) {
                                        const tcIcon = L.divIcon({ className: 'cyclone-icon', html: '<div style="font-size: 26px; text-shadow: 0 0 8px #ff5050; animation: spin-slow 4s linear infinite;">🌀</div>', iconSize: [32, 32], iconAnchor: [16, 16] });
                                        L.marker([lat, lon], {icon: tcIcon})
                                            .bindPopup(`<b>${name}</b><br>Alert Level: ${f.properties.alertlevel}<br><i>${f.properties.htmldescription}</i><br><a href="${f.properties.url.report}" target="_blank">View GDACS Report</a>`)
                                            .addTo(cycloneLayer);
                                    }
                                }
                            }
                            
                            // Add to monitoring list
                            const div = document.createElement('div');
                            div.className = 'alert-entry';
                            const borderCol = f.properties.alertlevel === 'Red' ? '#ff3838' : (f.properties.alertlevel === 'Orange' ? '#ffa502' : '#00ff66');
                            div.style.borderLeftColor = borderCol;
                            div.innerHTML = `<div class="alert-text"><strong>🌀 Cyclone: ${name}</strong><br>${f.properties.htmldescription}</div>`;
                            monList.appendChild(div);
                        }
                    });
                }
                
                // Process PAGASA Heavy Rainfall Warnings & Advisories
                if(pagasaData.features && pagasaData.features.length > 0) {
                    hasData = true;
                    
                    // Summarize by warning level for clean sidebar
                    const groupedLevels = {
                        "Red": [],
                        "Orange": [],
                        "Yellow": [],
                        "Advisory": []
                    };

                    pagasaData.features.forEach(f => {
                        const level = f.properties.alertlevel || 'Yellow';
                        const isRed = level === 'Red';
                        const isOrange = level === 'Orange';
                        const isYellow = level === 'Yellow';
                        const isAdvisory = level === 'Advisory';

                        let color = '#1ea7ff';
                        let rainTitle = '🔵 LIGHT-TO-MODERATE RAINFALL ADVISORY';
                        let rainDesc = f.properties.description || 'Occasional heavy rains affecting the area.';
                        let fillOpacity = 0.16;
                        let weight = 1.5;
                        let dashArray = '2, 6';

                        if (isRed) {
                            color = '#ff3838';
                            rainTitle = '🔴 RED RAINFALL WARNING (Torrential)';
                            rainDesc = f.properties.description || 'Serious FLOODING expected in low-lying areas.';
                            fillOpacity = 0.40;
                            weight = 3;
                            dashArray = '6, 3';
                        } else if (isOrange) {
                            color = '#ffa502';
                            rainTitle = '🟠 ORANGE RAINFALL WARNING (Intense)';
                            rainDesc = f.properties.description || 'FLOODING is THREATENING in flood-prone areas.';
                            fillOpacity = 0.32;
                            weight = 2.5;
                            dashArray = '5, 5';
                        } else if (isYellow) {
                            color = '#ffd32a';
                            rainTitle = '🟡 YELLOW RAINFALL ADVISORY (Heavy)';
                            rainDesc = f.properties.description || 'Possible FLOODING in low-lying areas.';
                            fillOpacity = 0.24;
                            weight = 2;
                            dashArray = '4, 4';
                        }

                        // Collect for sidebar grouping
                        const nameParts = (f.properties.name || '').split(',');
                        const provName = nameParts.length > 1 ? nameParts[1].trim() : nameParts[0].trim();
                        if (!groupedLevels[level]) groupedLevels[level] = [];
                        if (!groupedLevels[level].includes(provName)) groupedLevels[level].push(provName);

                        // Render on Map with High-Definition Municipality Polygon
                        L.geoJSON(f, {
                            style: { 
                                color: color, 
                                fillColor: color,
                                weight: weight, 
                                fillOpacity: fillOpacity, 
                                dashArray: dashArray 
                            }
                        }).bindPopup(`
                            <div style="font-family: var(--font-main, sans-serif); min-width: 220px;">
                                <div style="font-size: 14px; font-weight: 700; color: #fff; margin-bottom: 4px;">🌧️ ${f.properties.name}</div>
                                <div style="font-size: 12px; margin-bottom: 4px;"><strong>Warning Status:</strong> <span style="color:${color}; font-weight:bold;">${rainTitle}</span></div>
                                ${f.properties.rainfall_rate ? `<div style="font-size: 12px; color: #00ff66; margin-bottom: 4px;"><strong>Rainfall Rate:</strong> ${f.properties.rainfall_rate}</div>` : ''}
                                <div style="font-size: 12px; color: #e8fff1; margin-bottom: 6px; line-height: 1.4;">${rainDesc}</div>
                                <div style="font-size: 11px; color: #a9c4b7;">PAGASA NCR-PRSD Heavy Rainfall Warning & Hazard Monitoring</div>
                            </div>
                        `).addTo(cycloneLayer);
                    });

                    // Add structured summary entries to sidebar
                    if (groupedLevels["Red"].length > 0) {
                        const div = document.createElement('div');
                        div.className = 'alert-entry';
                        div.style.borderLeftColor = '#ff3838';
                        div.innerHTML = `<div class="alert-text"><strong>🔴 RED RAINFALL WARNING</strong><br>Torrential rain (>30 mm/h). Serious Flooding.<br><span style="color:#ff8888; font-size:12px;">Affected: ${groupedLevels["Red"].join(', ')}</span></div>`;
                        monList.appendChild(div);
                    }
                    if (groupedLevels["Orange"].length > 0) {
                        const div = document.createElement('div');
                        div.className = 'alert-entry';
                        div.style.borderLeftColor = '#ffa502';
                        div.innerHTML = `<div class="alert-text"><strong>🟠 ORANGE RAINFALL WARNING</strong><br>Intense rain (15-30 mm/h). Flooding Threatening.<br><span style="color:#ffcc66; font-size:12px;">Affected: ${groupedLevels["Orange"].join(', ')}</span></div>`;
                        monList.appendChild(div);
                    }
                    if (groupedLevels["Yellow"].length > 0) {
                        const div = document.createElement('div');
                        div.className = 'alert-entry';
                        div.style.borderLeftColor = '#ffd32a';
                        div.innerHTML = `<div class="alert-text"><strong>🟡 YELLOW RAINFALL ADVISORY</strong><br>Heavy rain (7.5-15 mm/h). Flooding Possible.<br><span style="color:#ffee88; font-size:12px;">Affected: ${groupedLevels["Yellow"].join(', ')}</span></div>`;
                        monList.appendChild(div);
                    }
                    if (groupedLevels["Advisory"].length > 0) {
                        const div = document.createElement('div');
                        div.className = 'alert-entry';
                        div.style.borderLeftColor = '#1ea7ff';
                        div.innerHTML = `<div class="alert-text"><strong>🔵 RAINFALL ADVISORY</strong><br>Light to moderate with occasional heavy rains.<br><span style="color:#80deea; font-size:12px;">Affected: ${groupedLevels["Advisory"].join(', ')}</span></div>`;
                        monList.appendChild(div);
                    }
                }
                
                if(!hasData) {
                    monList.innerHTML = '<div id="nodata_monitoring" style="color:#00ff66; text-align: center; padding: 10px;">No active global threats.</div>';
                }
            }

            // Initial fetch from backend cache (Instant)
            fetch('/api/warnings')
                .then(r => r.json())
                .then(res => { if (!window.versRewindActive) renderWarnings(res.data); })
                .catch(e => console.log("Warnings load error", e));
                
            // Listen for background polling updates
            socket.on('warnings_update', function(data) {
                console.log("Received warnings update from background thread");
                if (window.versRewindActive) return;  // a historical replay is on screen
                renderWarnings(data);
            });
            window.__versRenderWarnings = renderWarnings;
            window.__versMap = map;

            // Live Precipitation Hover Display
            const precipControl = L.control({position: 'topright'});
            precipControl.onAdd = function (map) {
                this._div = L.DomUtil.create('div', 'precip-info');
                this._div.style.background = 'rgba(20, 35, 45, 0.8)';
                this._div.style.color = '#00ff66';
                this._div.style.padding = '8px 12px';
                this._div.style.borderRadius = '6px';
                this._div.style.border = '1px solid #00ff66';
                this._div.style.fontSize = '14px';
                this._div.style.fontWeight = 'bold';
                this._div.style.display = 'none'; // Hidden by default
                this._div.style.boxShadow = '0 0 10px rgba(0, 255, 102, 0.3)';
                this.update('Hover map for rain data...');
                return this._div;
            };
            precipControl.update = function (text) {
                this._div.innerHTML = text;
            };
            precipControl.addTo(map);

            let precipTimeout = null;
            let lastMousePos = null;

            map.on('mousemove', function(e) {
                // Show the box when hovering begins
                precipControl._div.style.display = 'block';
                
                if(precipTimeout) clearTimeout(precipTimeout);
                lastMousePos = e.latlng;
                
                precipControl.update('Measuring rain at this spot...');
                
                precipTimeout = setTimeout(() => {
                    const lat = lastMousePos.lat.toFixed(4);
                    const lon = lastMousePos.lng.toFixed(4);
                    fetch(`https://api.open-meteo.com/v1/forecast?latitude=${lat}&longitude=${lon}&current=precipitation`)
                        .then(r => r.json())
                        .then(data => {
                            if(data && data.current) {
                                const rain = data.current.precipitation;
                                const color = rain > 10 ? '#ff5050' : (rain > 0 ? '#fa0' : '#00ff66');
                                precipControl.update(`Precipitation: <span style="color:${color}; font-size:16px;">${rain} mm/h</span>`);
                            } else {
                                precipControl.update('Rain data unavailable');
                            }
                        }).catch(() => {
                            precipControl.update('Rain data unavailable');
                        });
                }, 600);
            });
            
            map.on('mouseout', function() {
                if(precipTimeout) clearTimeout(precipTimeout);
                precipControl._div.style.display = 'none';
            });

            // Draw Safe Zones
            SAFE_ZONES.forEach(sz => {
                const circle = L.circleMarker([sz.lat, sz.lon], {
                    radius: 14,
                    color: '#00ff66',
                    fillColor: '#00ff66',
                    weight: 3,
                    opacity: 0.9,
                    fillOpacity: 0.3
                }).addTo(map)
                .bindPopup(`<b>${sz.name}</b><br>Emergency Assembly Point`);
                
                safeZoneCircleMap[sz.id] = circle;
                safeZoneLoad[sz.id] = 0;
            });

            // Update timestamp
            setInterval(() => {
                const now = new Date();
                document.getElementById('timestamp').textContent = now.toLocaleDateString('en-US', { 
                    weekday: 'long', month: 'short', day: 'numeric',
                    hour: '2-digit', minute: '2-digit', second: '2-digit'
                });
            }, 1000);

            // Fetch and render latest telemetry immediately on load
            fetch('/api/devices/latest')
                .then(r => r.json())
                .then(res => {
                    if (res && res.status === 'ok' && res.devices) {
                        for (const devId in res.devices) {
                            const p = res.devices[devId];
                            updateDeviceDisplay(devId, p, { fresh: false });
                            addOrUpdateMarker(devId, p.lat, p.lon, p);
                        }
                    }
                })
                .catch(err => console.warn('Could not fetch latest devices:', err));
        });

        // ---------- Node cards ----------
        // Big, glanceable figures for the kiosk. Element ids keep the old
        // val_<field>_<node> pattern so other code can still find them.
        const nodeSeen = {};
        const NODE_STALE_S = 30;
        const NODE_PILL = { ok: 'Normal', warn: 'Elevated risk', alarm: 'High risk', fault: 'Sensor fault', sos: 'SOS pressed' };

        function nodeTile(key, id, label) {
            return `<div class="nc-tile" id="tile_${key}_${id}" data-state="idle"><span class="nc-label">${label}</span><span class="nc-value" id="val_${key}_${id}">-</span></div>`;
        }

        function formatSensorDisplay(data, deviceId) {
            const id = deviceId;
            return `
                <div class="nc-sos" id="row_sos_${id}" hidden><span id="val_sos_${id}">SOS button pressed on this node</span></div>
                <div class="nc-risk" id="risk_${id}" data-state="ok">
                    <span class="nc-label">Risk score</span>
                    <span class="nc-risk-num"><b id="val_risk_${id}">-</b><small>/ 100</small></span>
                    <div class="nc-meter"><i id="bar_risk_${id}"></i></div>
                </div>
                <div class="nc-grid">
                    ${nodeTile('flood', id, 'Flood')}${nodeTile('fire', id, 'Fire')}${nodeTile('gas', id, 'Gas')}
                    ${nodeTile('life', id, 'Presence')}${nodeTile('quake', id, 'Shaking')}${nodeTile('humidity', id, 'Humidity')}
                </div>
                <div class="nc-battery" id="tile_bat_${id}" data-state="idle">
                    <span class="nc-label">Battery</span>
                    <div class="nc-meter"><i id="bar_bat_${id}"></i></div>
                    <span class="nc-value" id="val_bat_${id}">-</span>
                </div>`;
        }

        function setNodeTile(key, id, text, state, unit) {
            const v = document.getElementById(`val_${key}_${id}`);
            if (v) {
                v.textContent = text;
                if (unit) { const u = document.createElement('small'); u.textContent = unit; v.appendChild(u); }
            }
            const t = document.getElementById(`tile_${key}_${id}`);
            if (t) t.dataset.state = state;
        }

        function nodeIsSos(data) {
            return (data.sensors && (data.sensors.sos == 1 || data.sensors.manual_sos == 1 || data.sensors.manual == 1)) || data.manual_sos == 1 || data.sos == 1;
        }

        function refreshNodeFreshness(id) {
            const card = document.getElementById('device_card_' + id);
            const seenEl = document.getElementById('seen_' + id);
            const pill = document.getElementById('pill_' + id);
            if (!card || !seenEl || !pill) return;
            const t = nodeSeen[id];
            let stale = false;
            if (isPlaybackMode) {
                seenEl.textContent = 'Showing a recorded reading';
            } else if (!t) {
                seenEl.textContent = 'Last reading from before this page opened';
                stale = true;
            } else {
                const s = Math.max(0, Math.round((Date.now() - t) / 1000));
                stale = s > NODE_STALE_S;
                const ago = s < 90 ? `${s} s` : (s < 5400 ? `${Math.round(s / 60)} min` : `${Math.round(s / 3600)} h`);
                seenEl.textContent = stale ? `No reading for ${ago}` : (s < 3 ? 'Updated just now' : `Updated ${ago} ago`);
            }
            card.classList.toggle('is-stale', stale);
            const state = card.dataset.state || 'ok';
            const showStale = stale && (state === 'ok' || state === 'fault');
            pill.textContent = showStale ? 'No signal' : (NODE_PILL[state] || 'Normal');
            pill.dataset.state = showStale ? 'stale' : state;
        }
        setInterval(() => { for (const id in nodeSeen) refreshNodeFreshness(id); }, 1000);

        function updateGlobalBadge() {
            const hasHighRisk = Object.values(deviceData).some(d => d && d.risk_score > 50);
            const badge = document.getElementById('statusBadge');
            if (hasHighRisk) {
                badge.textContent = 'Critical alerts';
                badge.dataset.state = 'alert';
            } else {
                badge.textContent = 'All systems synced';
                badge.dataset.state = 'live';
            }
        }

        // opts.fresh === false: reading loaded from history, not just received.
        // opts.rerender: settings changed, keep the last-seen time.
        function updateDeviceDisplay(deviceId, data, opts) {
            opts = opts || {};
            if (!data) return;
            deviceData[deviceId] = data;
            if (!opts.rerender) nodeSeen[deviceId] = opts.fresh === false ? 0 : Date.now();

            const containerId = 'device_card_' + deviceId;
            let card = document.getElementById(containerId);
            if (!card) {
                card = document.createElement('div');
                card.className = 'card node-card';
                card.id = containerId;
                card.title = 'Tap to show this node on the map';
                card.innerHTML = `
                    <div class="nc-head">
                        <span class="nc-name"></span>
                        <span class="nc-pill" id="pill_${deviceId}" data-state="ok">Normal</span>
                    </div>
                    <div class="nc-meta"><span id="seen_${deviceId}">Waiting for a reading</span><span class="nc-hint">Tap to show on map</span></div>
                    <div id="${containerId}_content"></div>`;
                card.querySelector('.nc-name').textContent = deviceId;
                card.addEventListener('click', (e) => {
                    if (e.target.closest('button, input, a')) return;
                    const cur = deviceData[deviceId];
                    if (cur && cur.lat && cur.lon) {
                        map.setView([cur.lat, cur.lon], 17);
                        if (markers[deviceId]) markers[deviceId].openPopup();
                    }
                });
                const targetPanel = document.getElementById('rightpanel') || document.getElementById('leftpanel');
                if (targetPanel) targetPanel.appendChild(card);
                const content = document.getElementById(containerId + '_content');
                content.innerHTML = formatSensorDisplay(data, deviceId);

                // Camera feed (Feature 20)
                const camContainer = document.createElement('div');
                camContainer.innerHTML = `
                    <div class="cam-section" id="cam-${deviceId}" style="display:none; margin-top:8px;">
                        <img id="cam-img-${deviceId}" style="width:100%; border-radius:6px; border:1px solid #1c3a2b;" src="" onerror="this.style.display='none'">
                    </div>
                    <button type="button" class="cam-toggle nc-cam" onclick="toggleCam('${deviceId}')">Camera feed</button>`;
                content.appendChild(camContainer);
            }

            const thresholds = typeof getThresholds === 'function' ? getThresholds() : { flood: true, fire: true, gas: 200 };
            const isSos = nodeIsSos(data);
            const risk = Number(data.risk_score) || 0;

            let state = 'ok';
            if (isSos) state = 'sos';
            else if (risk > 80) state = 'alarm';
            else if (risk > 50) state = 'warn';
            else if (data.is_faulty) state = 'fault';
            card.dataset.state = state;

            const sosRow = document.getElementById(`row_sos_${deviceId}`);
            if (sosRow) sosRow.hidden = !isSos;

            if (data.risk_score !== undefined) {
                const elRisk = document.getElementById(`val_risk_${deviceId}`);
                if (elRisk) elRisk.textContent = risk;
                const bar = document.getElementById(`bar_risk_${deviceId}`);
                if (bar) bar.style.width = Math.min(100, Math.max(0, risk)) + '%';
                const box = document.getElementById(`risk_${deviceId}`);
                if (box) box.dataset.state = risk > 80 ? 'alarm' : (risk > 50 ? 'warn' : 'ok');
            }

            if (data.sensors) {
                const s = data.sensors;
                if (s.flood !== undefined) setNodeTile('flood', deviceId, s.flood ? 'Water' : 'Dry', s.flood ? (thresholds.flood ? 'alarm' : 'warn') : 'ok');
                if (s.fire !== undefined) setNodeTile('fire', deviceId, s.fire ? 'Fire' : 'Clear', s.fire ? (thresholds.fire ? 'alarm' : 'warn') : 'ok');
                if (s.gas !== undefined) setNodeTile('gas', deviceId, String(s.gas), s.gas > thresholds.gas ? 'alarm' : 'ok', 'ppm');
                const presence = s.life_form !== undefined ? s.life_form : s.intruder;
                if (presence !== undefined) setNodeTile('life', deviceId, presence ? 'Detected' : 'None', presence ? 'warn' : 'ok');
                if (s.earthquake !== undefined) setNodeTile('quake', deviceId, s.earthquake ? 'Shaking' : 'None', s.earthquake ? 'alarm' : 'ok');
                if (s.humidity !== undefined) setNodeTile('humidity', deviceId, String(s.humidity), 'ok', '%');
            }

            if (data.battery !== undefined) {
                const pct = Math.round(Number(data.battery) || 0);
                setNodeTile('bat', deviceId, `${pct}%`, pct < 20 ? 'alarm' : (pct < 50 ? 'warn' : 'ok'));
                const barBat = document.getElementById(`bar_bat_${deviceId}`);
                if (barBat) barBat.style.width = Math.min(100, Math.max(0, pct)) + '%';
            }

            refreshNodeFreshness(deviceId);

            if (data.lat !== undefined && data.lon !== undefined && data.risk_score !== undefined) {
                updateHeatmap(deviceId, data.lat, data.lon, data.risk_score);
                updateGeofencing(deviceId, data.lat, data.lon, data.risk_score);
            }

            updateGlobalBadge();
        }

        // Add or update marker on map and draw evacuation routing
        function addOrUpdateMarker(deviceId, lat, lon, data) {
            if(!lat || !lon || typeof map === "undefined" || !map) return;
            const isSosActive = (data.sensors && (data.sensors.sos == 1 || data.sensors.manual_sos == 1 || data.sensors.manual == 1)) || data.manual_sos == 1 || data.sos == 1;
            let color = isSosActive ? '#ff0033' : ((data.risk_score > 50) ? '#f44' : '#00ff66');
            if (data.is_faulty && !isSosActive) color = '#fa0';
            
            if (!window.hasAutoCentered && lat && lon) {
                map.setView([lat, lon], 16);
                window.hasAutoCentered = true;
            }

            if (markers[deviceId]) {
                markers[deviceId].setLatLng([lat, lon]);
                markers[deviceId].setStyle({color: color, fillColor: color});
            } else {
                const marker = L.circleMarker([lat, lon], {
                    radius: 14, color: color, weight: 3, opacity: 0.9, fillOpacity: 0.7
                }).addTo(map);
                markers[deviceId] = marker;
            }
            const sosBadge = isSosActive ? '<br><b style="color:#ff2222; font-size:13px;">🚨 MANUAL EMERGENCY SOS</b>' : '';
            markers[deviceId].bindPopup(`<b>${deviceId}</b><br>Risk Score: ${data.risk_score || 0}<br>Status: ${data.is_faulty ? 'Hardware Fault' : (data.risk_score > 50 ? 'Critical Alert' : 'Normal')}${sosBadge}`);
            
            // Route mapping to nearest safe zone
            if (data.risk_score > 50 && !data.is_faulty) {
                let nearest = null;
                let minDist = Infinity;
                SAFE_ZONES.forEach(sz => {
                    let d = Math.pow(sz.lat - lat, 2) + Math.pow(sz.lon - lon, 2);
                    if (d < minDist) {
                        minDist = d;
                        nearest = sz;
                    }
                });
                
                if (nearest) {
                    drawEvacuationRoute(deviceId, lat, lon, nearest);
                }
            } else {
                clearRoute(deviceId);
            }
        }


        function drawEvacuationRoute(deviceId, lat, lon, nearest) {
            clearRoute(deviceId);
            
            deviceSafeZoneTarget[deviceId] = nearest.id;
            
            const osrmUrl = `https://router.project-osrm.org/route/v1/driving/${lon},${lat};${nearest.lon},${nearest.lat}?overview=full&geometries=geojson&alternatives=true&steps=true`;
            
            fetch(osrmUrl)
                .then(res => res.json())
                .then(data => {
                    if (data.routes && data.routes.length > 0) {
                        const group = L.layerGroup().addTo(map);
                        routeLayerGroups[deviceId] = group;
                        activeDeviceRoutes[deviceId] = [];
                        
                        data.routes.slice(0, 3).forEach((route, idx) => {
                            const coords = route.geometry.coordinates.map(c => [c[1], c[0]]);
                            
                            let style = {};
                            if (idx === 0) {
                                style = { color: '#00ff66', weight: 5, opacity: 0.9 };
                            } else if (idx === 1) {
                                style = { color: '#1ea7ff', weight: 4, opacity: 0.5, dashArray: '8,4' };
                            } else {
                                style = { color: '#a9c4b7', weight: 4, opacity: 0.4, dashArray: '4,8' };
                            }
                            
                            const polyline = L.polyline(coords, style).addTo(group);
                            activeDeviceRoutes[deviceId].push({
                                polyline: polyline,
                                routeData: route,
                                index: idx
                            });
                            
                            const dist = (route.distance / 1000).toFixed(1) + ' km';
                            const dur = Math.round(route.duration / 60) + ' min';
                            polyline.bindTooltip('<b>Route ' + (idx + 1) + '</b><br>' + dur + ' (' + dist + ')', {
                                permanent: false,
                                sticky: true
                            });
                            
                            polyline.on('click', () => {
                                selectRoute(deviceId, idx);
                            });
                        });
                        
                        // Select primary route by default
                        selectRoute(deviceId, 0);
                    } else {
                        drawFallbackRoute(deviceId, lat, lon, nearest);
                    }
                })
                .catch(() => {
                    drawFallbackRoute(deviceId, lat, lon, nearest);
                });
        }

        function selectRoute(deviceId, routeIndex) {
            const routes = activeDeviceRoutes[deviceId];
            if (!routes) return;
            
            routes.forEach(r => {
                let style = {};
                if (r.index === routeIndex) {
                    if (r.index === 0) style = { color: '#00ff66', weight: 6, opacity: 1.0, dashArray: '' };
                    else if (r.index === 1) style = { color: '#1ea7ff', weight: 6, opacity: 1.0, dashArray: '' };
                    else style = { color: '#fa0', weight: 6, opacity: 1.0, dashArray: '' };
                    
                    r.polyline.setStyle(style);
                    r.polyline.bringToFront();
                    
                    routeLines[deviceId] = r.polyline;
                    
                    if (r.routeData.legs && r.routeData.legs[0].steps) {
                        displayDirections(r.routeData.legs[0].steps);
                    }
                } else {
                    if (r.index === 0) style = { color: '#00ff66', weight: 3, opacity: 0.3, dashArray: '4,4' };
                    else if (r.index === 1) style = { color: '#1ea7ff', weight: 3, opacity: 0.3, dashArray: '4,4' };
                    else style = { color: '#a9c4b7', weight: 3, opacity: 0.3, dashArray: '4,4' };
                    
                    r.polyline.setStyle(style);
                }
            });
            
            updateSafeZoneCapacity();
        }

        function drawFallbackRoute(deviceId, lat, lon, nearest) {
            clearRoute(deviceId);
            deviceSafeZoneTarget[deviceId] = nearest.id;
            
            routeLines[deviceId] = L.polyline([[lat, lon], [nearest.lat, nearest.lon]], {
                color: '#fa0',
                weight: 3,
                dashArray: '5, 10',
                opacity: 0.8
            }).addTo(map);
            
            updateSafeZoneCapacity();
        }

        function backupSystemCode() {
            const btn = event.target;
            const originalText = btn.textContent;
            btn.textContent = "Dispatched...";
            btn.disabled = true;
            
            fetch('/api/backup', { method: 'POST' })
                .then(res => res.json())
                .then(data => {
                    if (data.status === 'ok') {
                        alert("System backup email dispatched to erosrohantorres@gmail.com!");
                    } else {
                        alert("Backup failed: " + data.message);
                    }
                })
                .catch(err => {
                    alert("Error sending backup request: " + err);
                })
                .finally(() => {
                    btn.textContent = originalText;
                    btn.disabled = false;
                });
        }

        /* ---- Settings Modal ---- */
        function openSettings() {
            document.getElementById('settingsModal').classList.add('active');
            loadSettingsIntoForm();
            loadThresholdSettings();
            populateCameraConfigList();
        }
        function closeSettings() {
            document.getElementById('settingsModal').classList.remove('active');
        }

        function getThresholds() {
            try {
                const t = localStorage.getItem('vers_thresholds');
                if (t) return JSON.parse(t);
            } catch(e) {}
            return { gas: 200, flood: true, fire: true };
        }

        function getCameraIPs() {
            try {
                const ips = localStorage.getItem('vers_cam_ips');
                if (ips) return JSON.parse(ips);
            } catch(e) {}
            return {};
        }

        function populateCameraConfigList() {
            const container = document.getElementById('cam_ips_config_list');
            if (!container) return;
            container.innerHTML = '';
            
            const ips = getCameraIPs();
            const nodes = ['Node_01','Node_02','Node_03','V-Node_01','V-Node_02','V-Node_03','V-Node_04','V-Node_05','V-Node_06','V-Node_07','V-Node_08','V-Node_09','V-Node_10'];
            
            nodes.forEach(n => {
                const ip = ips[n] || '';
                const row = document.createElement('div');
                row.style.display = 'flex';
                row.style.justifyContent = 'space-between';
                row.style.alignItems = 'center';
                row.style.marginBottom = '6px';
                row.innerHTML = `<span style="font-size:13px; font-weight:bold;">${n}</span>
                                 <input type="text" class="cam-ip-input" data-device-id="${n}" value="${ip}" placeholder="e.g. 192.168.1.50" style="width:160px; padding:4px 8px; background:#0b141c; border:1px solid #1c3a2b; color:#fff; border-radius:3px; font-size:13px;">`;
                container.appendChild(row);
            });
        }

        function toggleCam(deviceId) {
            const div = document.getElementById('cam-' + deviceId);
            const img = document.getElementById('cam-img-' + deviceId);
            if (!div || !img) return;
            
            if (div.style.display === 'none') {
                const ips = getCameraIPs();
                const ip = ips[deviceId];
                if (!ip) {
                    alert('No Camera IP configured for ' + deviceId + ' in Settings -> Thresholds');
                    return;
                }
                img.src = 'http://' + ip + ':8080/?action=stream';
                img.style.display = 'block';
                div.style.display = 'block';
            } else {
                div.style.display = 'none';
                img.src = '';
            }
        }

        function loadThresholdSettings() {
            const t = getThresholds();
            document.getElementById('th_gas_global').value = t.gas;
            document.getElementById('th_flood_global').checked = t.flood;
            document.getElementById('th_fire_global').checked = t.fire;
        }

        function saveThresholdSettings() {
            const gas = parseInt(document.getElementById('th_gas_global').value) || 200;
            const flood = document.getElementById('th_flood_global').checked;
            const fire = document.getElementById('th_fire_global').checked;
            
            localStorage.setItem('vers_thresholds', JSON.stringify({ gas, flood, fire }));
            
            // Save Camera IPs
            const ips = {};
            document.querySelectorAll('.cam-ip-input').forEach(input => {
                const devId = input.dataset.deviceId;
                const val = input.value.trim();
                if (devId && val) {
                    ips[devId] = val;
                }
            });
            localStorage.setItem('vers_cam_ips', JSON.stringify(ips));
            
            showToast("Settings saved locally", "info");
            closeSettings();
            
            // Re-render node cards to apply new settings immediately
            for (let devId in deviceData) {
                updateDeviceDisplay(devId, deviceData[devId], { rerender: true });
            }
        }

        function switchTab(tabId) {
            document.querySelectorAll('.stab-panel').forEach(p => p.style.display = 'none');
            document.querySelectorAll('.stab').forEach(b => b.classList.remove('active'));
            document.getElementById(tabId).style.display = 'block';
            const btnId = 'stab-' + tabId.replace('tab-', '');
            const btn = document.getElementById(btnId);
            if (btn) btn.classList.add('active');
        }

        function loadSettingsIntoForm() {
            fetch('/api/settings')
                .then(r => r.json())
                .then(d => {
                    document.getElementById('cfg_smtp_server').value   = d.smtp_server  || '';
                    document.getElementById('cfg_smtp_port').value     = d.smtp_port    || '';
                    document.getElementById('cfg_sender_email').value  = d.sender_email || '';
                    document.getElementById('cfg_sender_password').value = '';  // always blank for security
                    document.getElementById('cfg_recipient_email').value = d.recipient_email || '';
                    if (document.getElementById('cfg_fb_page_handle')) document.getElementById('cfg_fb_page_handle').value = d.fb_page_handle || 'IloveTaguig';
                }).catch(() => {});
        }

        function saveSettings() {
            const msg = document.getElementById('settingsSaveMsg');
            const payload = {
                smtp_server:     document.getElementById('cfg_smtp_server').value.trim(),
                smtp_port:       parseInt(document.getElementById('cfg_smtp_port').value) || 587,
                sender_email:    document.getElementById('cfg_sender_email').value.trim(),
                sender_password: document.getElementById('cfg_sender_password').value,
                recipient_email: document.getElementById('cfg_recipient_email').value.trim(),
                dashboard_password: document.getElementById('cfg_dashboard_password').value,
                fb_page_handle: document.getElementById('cfg_fb_page_handle') ? document.getElementById('cfg_fb_page_handle').value.trim() : 'IloveTaguig'
            };
            fetch('/api/settings', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(payload)
            })
            .then(r => r.json())
            .then(d => {
                msg.style.display = 'block';
                if (d.status === 'ok') {
                    msg.style.background = 'rgba(0,255,102,.12)';
                    msg.style.color = '#00ff66';
                    msg.style.border = '1px solid #00ff66';
                    msg.textContent = '✅ Settings saved and applied.';
                    document.getElementById('cfg_dashboard_password').value = '';
                } else {
                    msg.style.background = 'rgba(255,80,80,.12)';
                    msg.style.color = '#ff5050';
                    msg.style.border = '1px solid #ff5050';
                    msg.textContent = '❌ ' + d.message;
                }
                setTimeout(() => { msg.style.display = 'none'; }, 4000);
            })
            .catch(e => {
                msg.style.display = 'block';
                msg.style.color = '#ff5050';
                msg.textContent = '❌ Network error: ' + e;
            });
        }

        let voiceEnabled = true;
        function applyDisplaySettings() {
            const showServices = document.getElementById('chk_services').checked;
            const showSafe     = document.getElementById('chk_safe_zones').checked;
            voiceEnabled       = document.getElementById('chk_voice').checked;

            // Toggle emergency service markers
            if (typeof emergencyMarkers !== 'undefined') {
                emergencyMarkers.forEach(m => showServices ? m.addTo(map) : m.remove());
            }
            // Toggle safe zone circles
            if (typeof safeZoneCircles !== 'undefined') {
                safeZoneCircles.forEach(c => showSafe ? c.addTo(map) : c.remove());
            }
            closeSettings();
        }

        function backupSystemCode() {
            const btn = document.getElementById('backupBtn');
            const msg = document.getElementById('backupMsg');
            btn.textContent = '⏳ Sending...';
            btn.disabled = true;

            fetch('/api/backup', { method: 'POST' })
                .then(r => r.json())
                .then(d => {
                    msg.style.display = 'block';
                    if (d.status === 'ok') {
                        msg.style.background = 'rgba(0,188,212,.12)';
                        msg.style.color = '#1ea7ff';
                        msg.style.border = '1px solid #1ea7ff';
                        msg.textContent = '📤 Backup dispatched — check your inbox!';
                    } else {
                        msg.style.background = 'rgba(255,80,80,.12)';
                        msg.style.color = '#ff5050';
                        msg.style.border = '1px solid #ff5050';
                        msg.textContent = '❌ ' + d.message;
                    }
                })
                .catch(e => {
                    msg.style.display = 'block';
                    msg.style.color = '#ff5050';
                    msg.textContent = '❌ Error: ' + e;
                })
                .finally(() => {
                    btn.textContent = '📤 Send Email Backup';
                    btn.disabled = false;
                });
        }

        function sendSimulatedData() {
            // Try new sim2_ IDs first, fall back to legacy IDs
            const deviceEl = document.getElementById('sim2_device') || document.getElementById('simulateDevice');
            const deviceId = deviceEl ? deviceEl.value : '';
            if (!deviceId) return alert('Please select a device');

            function getVal(newId, oldId) {
                const el = document.getElementById(newId) || document.getElementById(oldId);
                return el ? el.value : '0';
            }

            const data = {
                id: deviceId,
                timestamp: new Date().toISOString(),
                sensors: {
                    life_form: parseInt(getVal('sim2_life_form', 'simLifeForm')),
                    flood:     parseInt(getVal('sim2_flood',     'simFlood')),
                    fire:      parseInt(getVal('sim2_fire',      'simFire')),
                    humidity:  50,
                    gas:       parseInt(getVal('sim2_gas',       'simGas'))
                },
                battery: parseInt(getVal('sim2_battery', 'simBattery')),
                lat: parseFloat(getVal('sim2_lat', 'simLat')),
                lon: parseFloat(getVal('sim2_lon', 'simLon'))
            };

            fetch('/api/simulate', {
                method: 'POST',
                headers: {'Content-Type': 'application/json'},
                body: JSON.stringify(data)
            }).then(() => closeSettings()).catch(e => alert("Error: " + e));
        }

        function triggerEmergency() { fetch('/api/emergency', {method: 'POST'}); }

        function clearEmergency() {
            document.getElementById('alerts').innerHTML = '<div id="nodata">No active alerts</div>';
            for (let id in deviceData) {
                if (deviceData[id]) {
                    deviceData[id].risk_score = 0;
                    deviceData[id].is_faulty = false;
                    updateDeviceDisplay(id, deviceData[id], { rerender: true });
                }
            }
            updateGlobalBadge();
            for (let id in markers) {
                markers[id].setStyle({color: '#00ff66', fillColor: '#00ff66'});
            }
            Object.keys(routeLines).forEach(key => {
                map.removeLayer(routeLines[key]);
            });
            routeLines = {};
        }
        
        function togglePlaybackMode() {
            isPlaybackMode = !isPlaybackMode;
            const btn = document.getElementById('playbackToggleBtn');
            const controls = document.getElementById('playbackControls');
            const realTimeTs = document.getElementById('timestamp');
            const statusBadge = document.getElementById('statusBadge');
            
            if (isPlaybackMode) {
                btn.textContent = 'Back to live';
                btn.classList.add('is-active');
                controls.style.display = 'flex';
                realTimeTs.style.display = 'none';
                statusBadge.textContent = 'Playback paused';
                statusBadge.dataset.state = 'playback';
                
                fetch('/api/history?limit=1500')
                    .then(res => res.json())
                    .then(data => {
                        playbackLogs = data;
                        if (playbackLogs.length > 0) {
                            const slider = document.getElementById('playbackSlider');
                            slider.max = playbackLogs.length - 1;
                            slider.value = playbackLogs.length - 1;
                            showPlaybackLog(playbackLogs.length - 1);
                        } else {
                            alert("No historical logs available.");
                        }
                    });
            } else {
                btn.textContent = 'Playback';
                btn.classList.remove('is-active');
                controls.style.display = 'none';
                realTimeTs.style.display = 'block';
                statusBadge.textContent = 'All systems synced';
                statusBadge.dataset.state = 'live';
                Object.keys(routeLines).forEach(key => {
                    map.removeLayer(routeLines[key]);
                });
                routeLines = {};
                updateGlobalBadge();
            }
        }
        
        const TOTAL_BENCHMARK_FRAMES = 9071445;
        
        const sliderEl = document.getElementById('playbackSlider');
        if (sliderEl) {
            sliderEl.oninput = function() {
                showPlaybackLog(parseInt(this.value));
            };
        }
        
        function showPlaybackLog(index) {
            if (index < 0 || index >= playbackLogs.length) return;
            const log = playbackLogs[index];
            const payload = log.payload;
            const ts = log.timestamp;
            
            const logTime = new Date(ts);
            const timeStr = logTime.toLocaleDateString([], { month: 'short', day: 'numeric' }) + ' ' + logTime.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
            
            // Map sampled scrubber point to exact frame index in 9,071,445 dataset
            const currentFrame = Math.min(TOTAL_BENCHMARK_FRAMES, Math.max(1, Math.round(((index + 1) / playbackLogs.length) * TOTAL_BENCHMARK_FRAMES)));
            
            const timeEl = document.getElementById('playbackTime');
            if (timeEl) {
                timeEl.innerHTML = `<span style="color:#00ff66;">${timeStr}</span> <span style="color:#fa0; margin-left:8px; font-weight:700; font-family:monospace;">[#${currentFrame.toLocaleString()} / 9,071,445]</span>`;
            }
            
            const slider = document.getElementById('playbackSlider');
            if (slider) {
                slider.title = `Frame #${currentFrame.toLocaleString()} of 9,071,445 (7-Day Stress Run)`;
            }
            
            updateDeviceDisplay(log.device_id, payload);
            addOrUpdateMarker(log.device_id, payload.lat, payload.lon, payload);
        }
        
        function toggleEmergencyServicesOverlay(show) {
            serviceMarkers.forEach(m => map.removeLayer(m));
            serviceMarkers = [];
            
            if (show) {
                EMERGENCY_SERVICES.forEach(es => {
                    const marker = L.circleMarker([es.lat, es.lon], {
                        radius: 8,
                        color: '#1ea7ff',
                        fillColor: '#1ea7ff',
                        weight: 2,
                        opacity: 0.9,
                        fillOpacity: 0.7
                    }).addTo(map)
                    .bindPopup(`<b>🚑 EMERGENCY SERVICES</b><br><b>Name:</b> ${es.name}<br><b>Type:</b> ${es.type}`);
                    serviceMarkers.push(marker);
                });
            }
        }

        function requestGPS() {
            fetch('/api/request-gps', { method: 'POST' })
                .then(r => r.json())
                .then(data => {
                    showToast(data.message || 'GPS Request sent to all devices');
                })
                .catch(e => showToast('Failed to request GPS: ' + e));
        }
        const _settingsModalEl = document.getElementById('settingsModal');
        if (_settingsModalEl) {
            _settingsModalEl.addEventListener('click', function(e) { if (e.target === this) closeSettings(); });
        }
        // Close all dropdown menus if clicked outside
        window.addEventListener('click', function(e) {
            document.querySelectorAll('.ql-dropdown-menu.open').forEach(menu => {
                const parent = menu.closest('.ql-dropdown');
                if (parent && !parent.contains(e.target)) {
                    menu.classList.remove('open');
                }
            });
        });

        // Mobile map resize recalculation
        setTimeout(() => { if(typeof map !== 'undefined' && map) map.invalidateSize(); }, 500);
        window.addEventListener("resize", () => { if(typeof map !== 'undefined' && map) map.invalidateSize(); });
        // Feature 1: PAGASA Ticker
        // Bulletin file names -> plain sentences. Unknown documents are left out
        // rather than shown as raw file names.
        const PAGASA_DOCS = {
            'advisory': 'Weather advisory', 'tcadvisory': 'Tropical cyclone advisory',
            'tca': 'Tropical cyclone advisory', 'gale': 'Gale warning',
            'high seas': 'High seas forecast', 'pf': 'Public weather forecast',
            'tourist': 'Forecast for tourist destinations', 'asian': 'Forecast for Asian cities',
            'outlook': 'Weather outlook'
        };
        const PAGASA_KINDS = { tcb: 'Tropical cyclone bulletin', iws: 'Weather statement', tca: 'Tropical cyclone advisory' };
        function pagasaName(raw) {
            const pre = /^pre-/i.test(raw);
            const n = raw.replace(/^pre-/i, '').toLowerCase();
            const nice = n.charAt(0).toUpperCase() + n.slice(1);
            return pre ? nice + ' (before naming)' : nice;
        }
        function pagasaSentence(title) {
            const t = String(title || '').replace(/^[^A-Za-z0-9]+/, '').trim();
            let m = t.match(/^(TCB|IWS|TCA)#(\d+)\s+([A-Za-z-]+)/i);               // TCB#2 samuel
            if (m) return `${PAGASA_KINDS[m[1].toLowerCase()]} ${m[2]} for ${pagasaName(m[3])}`;
            m = t.match(/^([A-Za-z-]+)\s+(TCB|IWS|TCA)#(\d+)/i);                    // BASYANG IWS#3 8AM ...
            if (m) return `${PAGASA_KINDS[m[2].toLowerCase()]} ${m[3]} for ${pagasaName(m[1])}`;
            m = t.match(/^(bulletin|iws|tca)\s+([A-Za-z-]+)$/i);                     // bulletin samuel
            if (m && m[2].toLowerCase() !== 'pre') {
                const kind = m[1].toLowerCase() === 'bulletin' ? 'Tropical cyclone bulletin' : PAGASA_KINDS[m[1].toLowerCase()];
                return `Latest ${kind.charAt(0).toLowerCase() + kind.slice(1)} for ${pagasaName(m[2])}`;
            }
            return PAGASA_DOCS[t.toLowerCase()] || null;
        }
        function pagasaWhen(d) {
            const m = String(d || '').match(/^(\d{1,2})-(\w{3})-\d{4}\s+(\d{1,2}):(\d{2})/);
            if (!m) return '';
            let h = +m[3]; const ap = h >= 12 ? 'PM' : 'AM'; h = h % 12 || 12;
            return `${+m[1]} ${m[2]}, ${h}:${m[4]} ${ap}`;
        }
        function fetchPagasaTicker() {
            const content = document.getElementById('pagasaTickerContent');
            const esc = s => String(s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
            fetch('/api/pagasa')
                .then(res => res.json())
                .then(data => {
                    const seen = new Set();
                    const items = [];
                    (data.data || []).forEach(b => {
                        const text = pagasaSentence(b.title);
                        if (!text || seen.has(text)) return;
                        seen.add(text);
                        items.push(`<span class="tk-item">${esc(text)}<span class="tk-when">${esc(pagasaWhen(b.pubDate))}</span></span>`);
                    });
                    content.innerHTML = items.length ? items.join('') : '<span class="tk-item">No PAGASA bulletins right now</span>';
                })
                .catch(() => { content.textContent = 'PAGASA bulletins are unavailable offline'; });
        }

        // Feature 6: Analytics Heatmap
        function generateAnalyticsHeatmap() {
            const hours = document.getElementById('analytics_hours').value;
            fetch(`/api/heatmap?hours=${hours}`)
                .then(res => res.json())
                .then(data => {
                    if (heatLayer && Array.isArray(data.points)) {
                        heatLayer.setLatLngs(data.points);
                        document.getElementById('analytics_summary').style.display = 'block';
                        document.getElementById('asum_total').textContent = data.summary?.total || data.points.length;
                        document.getElementById('asum_device').textContent = data.summary?.highest_risk_device || 'N/A';
                        document.getElementById('asum_zone').textContent = data.summary?.most_active_zone || 'N/A';
                        showToast(`Heatmap updated for last ${hours} hours.`);
                        closeSettings();
                    }
                })
                .catch(e => {
                    console.warn(e);
                    showToast('Failed to fetch heatmap data', 'alert');
                });
        }
        
        window.addEventListener('load', () => {
            fetchPagasaTicker();
            setInterval(fetchPagasaTicker, 10 * 60 * 1000); // 10 minutes
        });

        // ==========================================
        // MOBILE APP MODE: FULLSCREEN MAP CONTROLLERS
        // ==========================================
        window.openMobilePanel = function(panelId) {
            const panel = document.getElementById(panelId);
            const isAlreadyOpen = panel && panel.classList.contains('mobile-open');
            window.closeMobilePanels();
            if (isAlreadyOpen) return;
            
            const backdrop = document.getElementById('mobileDrawerBackdrop');
            if (panel) panel.classList.add('mobile-open');
            if (backdrop) backdrop.classList.add('active');
            
            // Highlight active bottom nav button
            document.querySelectorAll('.mobile-nav-btn').forEach(b => b.classList.remove('active'));
            if (panelId === 'leftpanel') document.getElementById('mobNavAlerts')?.classList.add('active');
            if (panelId === 'rightpanel') document.getElementById('mobNavNodes')?.classList.add('active');
            if (panelId === 'mobileMenuDrawer') document.getElementById('mobNavMenu')?.classList.add('active');
        };

        window.closeMobilePanels = function() {
            document.querySelectorAll('#leftpanel, #rightpanel, #mobileMenuDrawer').forEach(el => el.classList.remove('mobile-open'));
            const backdrop = document.getElementById('mobileDrawerBackdrop');
            if (backdrop) backdrop.classList.remove('active');
            document.querySelectorAll('.mobile-nav-btn').forEach(b => b.classList.remove('active'));
            if (typeof map !== 'undefined' && map) setTimeout(() => map.invalidateSize(), 300);
        };

        // Close mobile drawers with Escape key
        window.addEventListener('keydown', function(e) {
            if (e.key === 'Escape') window.closeMobilePanels();
        });

// ==========================================
// SEISMIC ACTIVITY SLIDER (DOST-PHIVOLCS / USGS)
// ==========================================
let isSeismicMode = false;
let seismicEvents = [];
let seismicLayerGroup = null;
let isSeismicPlaying = false;
let seismicPlayTimer = null;
let seismicPreView = null;

function toggleSeismicMode() {
    isSeismicMode = !isSeismicMode;
    const btn = document.getElementById('seismicToggleBtn');
    const bar = document.getElementById('seismicFloatingBar');
    const statusBadge = document.getElementById('statusBadge');
    
    if (!seismicLayerGroup) {
        seismicLayerGroup = L.layerGroup().addTo(map);
    }
    
    if (isSeismicMode) {
        if (typeof isPlaybackMode !== 'undefined' && isPlaybackMode) {
            togglePlaybackMode();
        }
        
        // Save previous map view
        seismicPreView = { center: map.getCenter(), zoom: map.getZoom() };
        
        if (btn) {
            btn.textContent = 'Back to live';
            btn.classList.add('is-active');
        }
        if (bar) bar.style.display = 'flex';
        if (statusBadge) {
            statusBadge.textContent = 'Seismic replay (6 months)';
            statusBadge.dataset.state = 'replay';
        }

        // Fit map smoothly to Philippine bounds so all earthquakes are visible
        map.flyTo([12.8797, 121.7740], 6, { duration: 0.9 });
        
        fetch('/api/seismic/history?months=6&min_mag=3.0')
            .then(res => res.json())
            .then(data => {
                seismicEvents = data;
                if (seismicEvents.length > 0) {
                    const slider = document.getElementById('seismicSlider');
                    if (slider) {
                        slider.min = 0;
                        slider.max = seismicEvents.length - 1;
                        slider.value = seismicEvents.length - 1;
                    }
                    showSeismicEvent(seismicEvents.length - 1, false);
                } else {
                    alert("No seismic events available in database.");
                    toggleSeismicMode();
                }
            })
            .catch(err => console.error("Error loading seismic events:", err));
    } else {
        if (btn) {
            btn.textContent = 'Seismic activity';
            btn.classList.remove('is-active');
        }
        if (bar) bar.style.display = 'none';
        if (statusBadge) {
            statusBadge.textContent = 'All systems synced';
            statusBadge.dataset.state = 'live';
        }
        
        if (isSeismicPlaying) {
            toggleSeismicPlay();
        }
        if (seismicLayerGroup) {
            seismicLayerGroup.clearLayers();
        }
        // Restore previous map view
        if (seismicPreView) {
            map.flyTo(seismicPreView.center, seismicPreView.zoom, { duration: 0.8 });
            seismicPreView = null;
        }
        if (typeof updateGlobalBadge === 'function') {
            updateGlobalBadge();
        }
    }
}

function stepSeismic(delta) {
    const slider = document.getElementById('seismicSlider');
    if (!slider || !seismicEvents || seismicEvents.length === 0) return;
    let cur = parseInt(slider.value) + delta;
    if (cur < 0) cur = 0;
    if (cur >= seismicEvents.length) cur = seismicEvents.length - 1;
    slider.value = cur;
    showSeismicEvent(cur, true);
}

function toggleSeismicPlay() {
    const playBtn = document.getElementById('seismicPlayBtn');
    isSeismicPlaying = !isSeismicPlaying;
    if (isSeismicPlaying) {
        if (playBtn) {
            playBtn.innerHTML = '<span>⏸</span> Pause';
            playBtn.style.background = '#e056fd';
        }
        seismicPlayTimer = setInterval(() => {
            const slider = document.getElementById('seismicSlider');
            if (!slider || !seismicEvents || seismicEvents.length === 0) return;
            let cur = parseInt(slider.value);
            if (cur >= seismicEvents.length - 1) {
                cur = 0;
            } else {
                cur += 1;
            }
            slider.value = cur;
            showSeismicEvent(cur, false);
        }, 550);
    } else {
        if (playBtn) {
            playBtn.innerHTML = '<span>▶</span> Play';
            playBtn.style.background = '#1ea7ff';
        }
        clearInterval(seismicPlayTimer);
        seismicPlayTimer = null;
    }
}

function showSeismicEvent(index, shouldPan) {
    if (!seismicLayerGroup || index < 0 || index >= seismicEvents.length) return;
    const ev = seismicEvents[index];
    const mag = Number(ev.magnitude);
    const depth = Number(ev.depth);
    const lat = Number(ev.lat);
    const lon = Number(ev.lon);
    
    let color = '#ffd32a';
    let label = 'Minor';
    let ringRadiusKm = 40;
    if (mag >= 6.0) {
        color = '#ff3838';
        label = 'Severe';
        ringRadiusKm = 160;
    } else if (mag >= 5.0) {
        color = '#ff793f';
        label = 'Moderate';
        ringRadiusKm = 90;
    } else if (mag >= 4.0) {
        color = '#fbc531';
        label = 'Light';
        ringRadiusKm = 50;
    }
    
    const timeStr = new Date(ev.epoch_ms).toLocaleString('en-US', {
        month: 'short', day: 'numeric', year: 'numeric',
        hour: '2-digit', minute: '2-digit'
    });
    
    const timeEl = document.getElementById('seismicTime');
    if (timeEl) timeEl.textContent = timeStr;
    
    const idxEl = document.getElementById('seismicIndex');
    if (idxEl) idxEl.textContent = `[#${index+1}/${seismicEvents.length}]`;
    
    const badgeEl = document.getElementById('seismicBadge');
    if (badgeEl) {
        badgeEl.textContent = `M ${mag.toFixed(1)} (${label})`;
        badgeEl.style.background = color;
        badgeEl.style.color = (mag >= 5.0) ? '#fff' : '#000';
    }
    
    const placeEl = document.getElementById('seismicPlace');
    if (placeEl) {
        placeEl.textContent = `Depth: ${depth.toFixed(1)} km • ${ev.place}`;
        placeEl.title = ev.place;
    }
    
    seismicLayerGroup.clearLayers();
    
    // Outer isoseismal felt wave
    L.circle([lat, lon], {
        radius: ringRadiusKm * 1000,
        color: color,
        weight: 1.5,
        fillColor: color,
        fillOpacity: 0.12,
        dashArray: '5, 5'
    }).addTo(seismicLayerGroup);
    
    // Inner high-shaking zone
    L.circle([lat, lon], {
        radius: (ringRadiusKm * 0.4) * 1000,
        color: color,
        weight: 2,
        fillColor: color,
        fillOpacity: 0.25
    }).addTo(seismicLayerGroup);
    
    // Epicenter core marker
    const epicenter = L.circleMarker([lat, lon], {
        radius: 8 + Math.min(mag * 2, 16),
        color: '#ffffff',
        weight: 2,
        fillColor: color,
        fillOpacity: 0.95
    }).addTo(seismicLayerGroup);
    
    const popupHtml = `
        <div style="font-family:sans-serif; color:#111; min-width:200px;">
            <div style="font-size:12px; font-weight:bold; color:${color === '#ffd32a' ? '#d35400' : color}; margin-bottom:4px;">
                🌋 DOST-PHIVOLCS / USGS
            </div>
            <div style="font-size:16px; font-weight:800; margin-bottom:4px;">Magnitude ${mag.toFixed(1)}</div>
            <div style="font-size:12px; margin-bottom:2px;"><b>Location:</b> ${ev.place}</div>
            <div style="font-size:12px; margin-bottom:2px;"><b>Depth:</b> ${depth} km</div>
            <div style="font-size:12px; margin-bottom:2px;"><b>Date:</b> ${timeStr}</div>
        </div>
    `;
    epicenter.bindPopup(popupHtml, { autoPan: false });
    
    // Smooth, non-blocking viewport check
    if (shouldPan && !map.getBounds().contains([lat, lon])) {
        map.panTo([lat, lon], { animate: false });
    }
}

// Bind slider listeners after DOM loads
document.addEventListener('DOMContentLoaded', function() {
    const slider = document.getElementById('seismicSlider');
    if (slider) {
        slider.addEventListener('input', function() {
            showSeismicEvent(parseInt(this.value), false);
        });
        slider.addEventListener('change', function() {
            showSeismicEvent(parseInt(this.value), true);
        });
    }
});