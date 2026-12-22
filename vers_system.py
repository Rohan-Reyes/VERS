import eventlet
eventlet.monkey_patch()
import json
import re
from html import escape as html_escape
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.base import MIMEBase
from email import encoders
import time
import sqlite3
import os
UPLOAD_FOLDER = os.path.join(os.path.dirname(__file__), 'static', 'uploads')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
import secrets
import csv
import io
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, date, timezone, timedelta
from threading import Thread, Event
import queue
import google.genai as genai
from html import escape
from vers_advisory import draft_advisory

try:
    from flask import Flask, jsonify, render_template_string, request, session, redirect, url_for, Response, render_template, abort, send_file
    from flask_socketio import SocketIO, emit
    import paho.mqtt.client as mqtt
    from apscheduler.schedulers.background import BackgroundScheduler
except Exception as e:
    raise SystemExit(f"Missing dependency or import error: {e}\nTry running: pip install flask flask-socketio paho-mqtt apscheduler google-genai")

# =========================
# CONFIG
# =========================
MQTT_BROKER = "localhost"
MQTT_PORT = 1883
MQTT_USER = None
MQTT_PASS = None

MQTT_SENSOR_TOPIC = "vers/data/+"
MQTT_CMD_TOPIC_ALL = "vers/cmd/all"

DAILY_GPS_TIME = "02:00"
DB_PATH = os.path.join("data", "vers_data.db")

FLASK_HOST = os.environ.get("VERS_HOST", "127.0.0.1")
FLASK_PORT = int(os.environ.get("PORT", 5000))

# Initialize Gemini AI client for processing emergencies
# This will pick up GEMINI_API_KEY from environment
ai_client = None
try:
    ai_client = genai.Client()
    print("Gemini AI client initialized successfully.")
except Exception:
    print("[AI] Gemini is unconfigured. Workers AI and handbook retrieval are available as configured.")

last_alert_time = {}

# =========================
# APP & SOCKETIO
# =========================
app = Flask(__name__)
STARTED_AT = time.time()
# Session-signing key is resolved securely (env var, then a persisted random value)
# further down via _ensure_flask_secret(); this placeholder is overwritten before
# the server ever starts accepting requests.
app.secret_key = os.environ.get("FLASK_SECRET_KEY") or secrets.token_hex(32)
app.config["SESSION_COOKIE_NAME"] = "vers_operator_session"
app.config["SESSION_COOKIE_SAMESITE"] = "Lax"
app.config["SESSION_COOKIE_HTTPONLY"] = True
# Set VERS_SECURE_COOKIE=1 when the site is only reached over HTTPS (Cloudflare tunnel).
app.config["SESSION_COOKIE_SECURE"] = os.environ.get("VERS_SECURE_COOKIE") == "1"
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(hours=12)
if os.environ.get("VERS_BEHIND_PROXY") == "1":
    # The tunnel terminates TLS; trust its X-Forwarded-Proto/Host so redirects stay on https.
    from werkzeug.middleware.proxy_fix import ProxyFix
    app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1)
app.config['MAX_CONTENT_LENGTH'] = 12 * 1024 * 1024  # 12MB cap on any single request body (uploads, etc.)
socketio = SocketIO(app, async_mode='eventlet')

# =========================
# CONTEXT & AI ENGINE
# =========================
HANDBOOK_CONTEXT = """
VERS Critical Infrastructure Handbook (v2.4)
============================================
1. FIRE EMERGENCY
- Priority: Immediate Evacuation.
- Protocol: Do not use elevators. If safe, use fire extinguishers for small localized fires. 
- Systems: Turn off gas valves. Secure HVAC systems to prevent smoke spread.

2. FLOOD THREAT
- Priority: Equipment Protection & High Ground.
- Protocol: Move personnel to higher ground immediately. Do not walk through moving water.
- Systems: Turn off main electrical breakers in affected zones. Deploy water barriers if available.

3. LIFE FORM DETECTION (Restricted Zones)
- Priority: Intrusion Assessment & Containment.
- Protocol: No life forms should be present in restricted zones during emergencies. Assess if it's trapped personnel or unauthorized entry.
- Systems: Lock down adjacent sectors. Activate intercom warning. Alert local authorities if unauthorized.

4. GAS LEAK
- Priority: Ventilation & Spark Prevention.
- Protocol: Evacuate area immediately upwind. Do NOT use electrical switches, radios, or cell phones in the hot zone.
- Systems: Ensure maximum ventilation if automated. Shut down main gas supply valves if safely accessible.

5. SEVERE WEATHER / HIGH WIND
- Priority: Structural Integrity.
- Protocol: Secure loose equipment. Stay clear of windows and exterior walls.
- Systems: Lower antennas or deployable structures. Switch to backup power if grid instability is detected.
"""

# =========================
# EMAIL/SMTP CONFIGURATION
# =========================
# NOTE: no real credentials belong here as fallback literals — this file is committed to a
# public repo. Unset values fall back to a harmless sentinel that the "is SMTP configured?"
# checks below already treat as "not configured", instead of a working password.
SMTP_SERVER = os.environ.get("SMTP_SERVER", "smtp.gmail.com")
SMTP_PORT = int(os.environ.get("SMTP_PORT", "587"))
SENDER_EMAIL = os.environ.get("SENDER_EMAIL", "erosrohantorres@gmail.com")
SENDER_PASSWORD = os.environ.get("SENDER_PASSWORD", "your_16char_app_password").replace(" ", "")
RECIPIENT_EMAIL = os.environ.get("RECIPIENT_EMAIL", "erosrohantorres@gmail.com")

SETTINGS_PATH = "data/settings.json"
AUDIT_LOG_PATH = "data/audit.log"

# Publicly-known placeholder — _ensure_dashboard_password() below rotates the live
# password to a random value on startup if it's still ever equal to this.
LEAKED_DEFAULT_DASHBOARD_PASSWORD = "vers2024"
DASHBOARD_PASSWORD = LEAKED_DEFAULT_DASHBOARD_PASSWORD
API_KEY = ""
OWM_API_KEY = ""
FLASK_SECRET_KEY = None

FB_PAGE_HANDLE = "IloveTaguig"
FB_ACCESS_TOKEN = ""

def load_settings():
    global SMTP_SERVER, SMTP_PORT, SENDER_EMAIL, SENDER_PASSWORD, RECIPIENT_EMAIL, API_KEY, DASHBOARD_PASSWORD, OWM_API_KEY, FB_PAGE_HANDLE, FB_ACCESS_TOKEN
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r") as f:
                data = json.load(f)
                SMTP_SERVER = data.get("smtp_server", SMTP_SERVER)
                SMTP_PORT = int(data.get("smtp_port", SMTP_PORT))
                SENDER_EMAIL = data.get("sender_email", SENDER_EMAIL)
                SENDER_PASSWORD = data.get("sender_password", SENDER_PASSWORD).replace(" ", "")
                RECIPIENT_EMAIL = data.get("recipient_email", RECIPIENT_EMAIL)
                API_KEY = data.get("api_key", "")
                DASHBOARD_PASSWORD = data.get("dashboard_password", DASHBOARD_PASSWORD)
                OWM_API_KEY = data.get("owm_api_key", "")
                FB_PAGE_HANDLE = data.get("fb_page_handle", "IloveTaguig")
                FB_ACCESS_TOKEN = data.get("fb_access_token", "")
                print("[CONFIG] Loaded settings from data/settings.json")
        except Exception as e:
            print(f"[CONFIG] Error loading settings.json: {e}")

def _ensure_api_key():
    """Ensures API_KEY is set; generates and persists one if missing."""
    global API_KEY
    if API_KEY:
        return
    API_KEY = secrets.token_hex(16)
    print("[CONFIG] Generated a new API key.")
    # Persist it alongside existing settings
    os.makedirs("data", exist_ok=True)
    existing = {}
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r") as f:
                existing = json.load(f)
        except Exception:
            pass
    existing["api_key"] = API_KEY
    try:
        with open(SETTINGS_PATH, "w") as f:
            json.dump(existing, f, indent=4)
    except Exception as e:
        print(f"[CONFIG] Could not persist API key: {e}")

def _read_settings_file():
    if os.path.exists(SETTINGS_PATH):
        try:
            with open(SETTINGS_PATH, "r") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def _write_settings_file(data):
    os.makedirs("data", exist_ok=True)
    try:
        with open(SETTINGS_PATH, "w") as f:
            json.dump(data, f, indent=4)
        return True
    except Exception as e:
        print(f"[CONFIG] Could not persist settings.json: {e}")
        return False

def _ensure_flask_secret():
    """Ensures the Flask session-signing secret is a securely generated value, not the
    hardcoded literal that used to live in source (which would let anyone forge a
    logged-in session cookie for this public repo's codebase). Persists it so sessions
    survive restarts, unless FLASK_SECRET_KEY is set in the environment."""
    global FLASK_SECRET_KEY
    env_secret = os.environ.get("FLASK_SECRET_KEY")
    if env_secret:
        FLASK_SECRET_KEY = env_secret
        return
    existing = _read_settings_file()
    key = existing.get("flask_secret_key")
    if not key:
        key = secrets.token_hex(32)
        existing["flask_secret_key"] = key
        if _write_settings_file(existing):
            print("[SECURITY] Generated and persisted a new Flask session-signing secret.")
    FLASK_SECRET_KEY = key

def _ensure_dashboard_password():
    """Rotates DASHBOARD_PASSWORD off the publicly-known default it used to hardcode.
    Runs after load_settings(), so this only fires if the *effective* password
    (env/settings-file included) still resolves to the leaked literal."""
    global DASHBOARD_PASSWORD
    if DASHBOARD_PASSWORD != LEAKED_DEFAULT_DASHBOARD_PASSWORD:
        return
    new_password = secrets.token_urlsafe(9)
    DASHBOARD_PASSWORD = new_password
    existing = _read_settings_file()
    existing["dashboard_password"] = new_password
    _write_settings_file(existing)
    print("=" * 70)
    print("[SECURITY] Operator dashboard password was the known public default.")
    print("[SECURITY] Rotated the password in data/settings.json.")
    print("[SECURITY] Change it anytime via Settings > Email/SMTP tab.")
    print("=" * 70)

def save_settings_to_file(smtp_server, smtp_port, sender_email, sender_password, recipient_email, dashboard_password=None, owm_api_key=None, fb_page_handle=None, fb_access_token=None):
    global DASHBOARD_PASSWORD, OWM_API_KEY, FB_PAGE_HANDLE, FB_ACCESS_TOKEN
    if dashboard_password is not None:
        DASHBOARD_PASSWORD = dashboard_password
    if owm_api_key is not None:
        OWM_API_KEY = owm_api_key
    if fb_page_handle is not None:
        FB_PAGE_HANDLE = fb_page_handle
    if fb_access_token is not None:
        FB_ACCESS_TOKEN = fb_access_token
    os.makedirs("data", exist_ok=True)
    try:
        with open(SETTINGS_PATH, "w") as f:
            json.dump({
                "smtp_server": smtp_server,
                "smtp_port": int(smtp_port),
                "sender_email": sender_email,
                "sender_password": sender_password,
                "recipient_email": recipient_email,
                "api_key": API_KEY,
                "dashboard_password": DASHBOARD_PASSWORD,
                "owm_api_key": OWM_API_KEY,
                "fb_page_handle": FB_PAGE_HANDLE,
                "fb_access_token": FB_ACCESS_TOKEN,
                "flask_secret_key": FLASK_SECRET_KEY,
                "area_code": AREA_CODE
            }, f, indent=4)
        return True
    except Exception as e:
        print(f"[CONFIG] Error saving settings.json: {e}")
        return False

# Load persistent settings on startup
load_settings()
_ensure_api_key()
_ensure_flask_secret()
_ensure_dashboard_password()

# Each VERS install serves one area; operators must give its code to sign in.
# Per-node battery override for demos: settings.json "battery_override": {"<node id>": <percent>}.
# Remove the key to report the node's own reading again.
try:
    BATTERY_OVERRIDE = {str(k): float(v) for k, v in (_read_settings_file().get("battery_override") or {}).items()}
except Exception:
    BATTERY_OVERRIDE = {}
AREA_CODE = (os.environ.get("VERS_AREA_CODE") or _read_settings_file().get("area_code") or "TAGUIG").strip().upper()
app.secret_key = FLASK_SECRET_KEY

from functools import wraps
import vers_bulletin
import vers_warnlog
import vers_public
import vers_seismic
import vers_gdacs

def require_login(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not session.get('logged_in'):
            return jsonify({'status': 'error', 'message': 'Operator sign-in required'}), 401
        return f(*args, **kwargs)
    return decorated_function

# =========================
# LOGIN BRUTE-FORCE THROTTLE
# =========================
# Tracked per-account rather than per-IP: this system has a single "operator" account,
# and requests can arrive via a Cloudflare tunnel where the real client IP isn't always
# distinguishable, so a per-IP limit alone could be trivially bypassed.
LOGIN_MAX_ATTEMPTS = 5
LOGIN_LOCKOUT_SECONDS = 300  # 5 minutes
LOGIN_MAX_TOTAL = 60
_login_failures = []  # (timestamp, client) of recent failed attempts

def _login_client():
    # nginx listens on loopback only, so this header comes from the Cloudflare tunnel.
    return request.headers.get("CF-Connecting-IP") or request.remote_addr

def _login_rate_limited():
    now = time.time()
    while _login_failures and now - _login_failures[0][0] > LOGIN_LOCKOUT_SECONDS:
        _login_failures.pop(0)
    client = _login_client()
    mine = sum(1 for _, who in _login_failures if who == client)
    return mine >= LOGIN_MAX_ATTEMPTS or len(_login_failures) >= LOGIN_MAX_TOTAL

def _record_login_attempt():
    _login_failures.append((time.time(), _login_client()))

def _clear_login_attempts():
    client = _login_client()
    _login_failures[:] = [item for item in _login_failures if item[1] != client]

# =========================
# AUDIT LOG
# =========================
def write_audit(action, detail, session_id="system"):
    """Appends a JSON audit log entry to data/audit.log"""
    os.makedirs("data", exist_ok=True)
    entry = json.dumps({
        "ts": datetime.now(timezone.utc).isoformat(),
        "action": action,
        "detail": detail,
        "session": session_id
    })
    try:
        with open(AUDIT_LOG_PATH, "a") as f:
            f.write(entry + "\n")
    except Exception as e:
        print(f"[AUDIT] Error writing audit log: {e}")

# =========================
# API KEY AUTH
# =========================
def check_api_key():
    """Returns True if a valid API key is present in the request header or query param."""
    body = request.get_json(silent=True)
    provided = request.headers.get("X-API-Key") or request.args.get("api_key")
    if not provided and isinstance(body, dict):
        provided = body.get("api_key")
    return bool(API_KEY and isinstance(provided, str) and secrets.compare_digest(provided.encode(), API_KEY.encode()))

PUBLIC_ENDPOINTS = {"public_home", "public_welcome_redirect", "healthz", "public_overview", "public_status", "public_report_form", "submit_public_report"} | vers_public.ENDPOINTS
API_CLIENT_ENDPOINTS = {"api_simulate", "api_emergency", "api_dispatch"}


@app.before_request
def protect_operator_routes():
    if request.endpoint is None:
        return None
    if request.endpoint == "static":
        filename = request.view_args.get("filename", "")
        if not filename.startswith("uploads/"):
            return None
    if request.method not in {"GET", "HEAD", "OPTIONS"}:
        origin = request.headers.get("Origin")
        trusted = {request.host_url.rstrip("/"), os.environ.get("VERS_PUBLIC_URL")}
        if origin and origin not in trusted:
            abort(403)
        if request.headers.get("Sec-Fetch-Site") == "cross-site":
            abort(403)
    if request.endpoint in PUBLIC_ENDPOINTS | {"login", "auth_status", "kiosk_login"}:
        return None
    if request.endpoint in API_CLIENT_ENDPOINTS and check_api_key():
        return None
    if not session.get("logged_in"):
        if request.endpoint == "index":
            return redirect(url_for("login"))
        abort(401)


@app.after_request
def protect_operator_responses(response):
    response.headers["X-Content-Type-Options"] = "nosniff"
    if request.endpoint not in PUBLIC_ENDPOINTS | {"hybrid_tile"} and (
        request.endpoint != "static" or request.view_args.get("filename", "").startswith("uploads/")
    ):
        response.headers["Cache-Control"] = "no-store"
    return response


def build_html_template(title, content_html, color_accent="#00ff66"):
    return f"""
    <!DOCTYPE html>
    <html>
    <head>
        <meta charset="utf-8">
        <style>
            body {{
                background-color: #0b0f10;
                color: #cfe8d6;
                font-family: 'Segoe UI', Arial, sans-serif;
                margin: 0;
                padding: 20px;
            }}
            .container {{
                max-width: 600px;
                margin: 0 auto;
                background-color: #14232d;
                border: 1px solid #1e3640;
                border-radius: 8px;
                overflow: hidden;
            }}
            .header {{
                background-color: #071018;
                border-bottom: 2px solid {color_accent};
                padding: 20px;
                text-align: center;
            }}
            .header h1 {{
                margin: 0;
                font-size: 20px;
                color: #ffffff;
                letter-spacing: 1px;
                text-transform: uppercase;
            }}
            .content {{
                padding: 25px;
                font-size: 14px;
                line-height: 1.6;
            }}
            .footer {{
                background-color: #071018;
                border-top: 1px solid #1e3640;
                padding: 15px;
                text-align: center;
                font-size: 11px;
                color: #8a9fa0;
            }}
            .highlight {{
                color: {color_accent};
                font-weight: bold;
            }}
            .button {{
                display: inline-block;
                padding: 10px 20px;
                margin-top: 15px;
                background-color: {color_accent};
                color: #000000;
                text-decoration: none;
                font-weight: bold;
                border-radius: 4px;
                text-align: center;
            }}
        </style>
    </head>
    <body>
        <div class="container">
            <div class="header">
                <h1>{title}</h1>
            </div>
            <div class="content">
                {content_html}
            </div>
            <div class="footer">
                VERS - Critical Infrastructure Monitoring System &copy; 2026<br>
                Barangay Bagumbayan, Taguig City, Philippines
            </div>
        </div>
    </body>
    </html>
    """

email_queue = queue.Queue()

def email_worker_task():
    while True:
        try:
            task = email_queue.get(block=True)
            device_id = task.get("device_id")
            subject = task.get("subject")
            body = task.get("body")
            html_body = task.get("html_body")
            
            msg = MIMEMultipart("alternative")
            msg['From'] = SENDER_EMAIL
            msg['To'] = RECIPIENT_EMAIL
            msg['Subject'] = f"[VERS ALERT] {subject} - {device_id}"
            
            msg.attach(MIMEText(body, 'plain'))
            if html_body:
                msg.attach(MIMEText(html_body, 'html'))
            
            server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=10)
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, RECIPIENT_EMAIL, msg.as_string())
            server.close()
            print(f"[SMTP] Email alert sent successfully to {RECIPIENT_EMAIL} for {device_id}")
            write_audit("EMAIL_ALERT_SENT", f"device={device_id} subject={subject} to={RECIPIENT_EMAIL}")
            eventlet.sleep(0.5)
        except Exception as e:
            print(f"[SMTP] Error sending email alert: {e}")

email_thread = Thread(target=email_worker_task, daemon=True)
email_thread.start()

def send_email_alert(device_id, subject, body, html_body=None):
    """Sends an email alert using SMTP by queuing it for the background worker"""
    if not SENDER_PASSWORD or SENDER_PASSWORD == "your_16char_app_password":
        print(f"[SMTP] Email alert skipped: SENDER_PASSWORD not configured. Subject: {subject}")
        return False
    email_queue.put({
        "device_id": device_id,
        "subject": subject,
        "body": body,
        "html_body": html_body
    })

def _coerce_int(value, default=0):
    """Best-effort int conversion that never raises (a malformed sensor reading
    shouldn't take down processing for the whole payload)."""
    try:
        return int(value)
    except (TypeError, ValueError):
        try:
            return int(float(value))
        except (TypeError, ValueError):
            return default

def _prepare_sensor_payload(payload):
    """Normalizes an incoming telemetry payload's 'sensors' block: guarantees a dict
    (a node/simulator sending a non-dict there used to raise AttributeError and drop
    the whole message), and folds in a top-level 'battery' reading — every real
    producer (vers_simulator.py, app.js's /api/simulate) sends battery as a sibling
    of 'sensors', not inside it, so calculate_risk() was never actually seeing it."""
    if not isinstance(payload, dict):
        return {}
    sensors = payload.get('sensors', {})
    if not isinstance(sensors, dict):
        sensors = {}
    sensors = dict(sensors)
    if 'battery' not in sensors and 'battery' in payload:
        sensors['battery'] = payload.get('battery')
    if 'manual_sos' not in sensors and 'manual_sos' in payload:
        sensors['manual_sos'] = payload.get('manual_sos')
    if 'sos' not in sensors and 'sos' in payload:
        sensors['sos'] = payload.get('sos')
    return sensors

def calculate_risk(sensor_data):
    """Calculates risk score based on sensor state, identifies emergencies, and detects faults"""
    if not isinstance(sensor_data, dict):
        sensor_data = {}

    risk = 0
    emergencies = []
    is_faulty = False
    faults = []

    # Extract values safely — a reading that fails to coerce is itself treated as a
    # hardware fault rather than raising (which used to crash message handling and
    # silently drop the entire telemetry frame, including any real fire/flood flag on it).
    def _num_field(name, default, label, to_int=True):
        raw = sensor_data.get(name, default)
        try:
            return int(raw) if to_int else float(raw)
        except (TypeError, ValueError):
            try:
                value = float(raw)
                return int(value) if to_int else value
            except (TypeError, ValueError):
                is_faulty_flags.append(f'Malformed {label} Reading')
                return default

    is_faulty_flags = []
    humidity = _num_field('humidity', 50, 'Humidity')
    gas = _num_field('gas', 0, 'Gas')
    fire = _num_field('fire', 0, 'Fire')
    flood = _num_field('flood', 0, 'Flood')
    life_form = _num_field('life_form', 0, 'Life-Form') or _num_field('intruder', 0, 'Intruder')
    sos = _num_field('sos', 0, 'SOS') or _num_field('manual_sos', 0, 'Manual SOS') or _num_field('manual', 0, 'Manual')
    battery = _num_field('battery', 80, 'Battery', to_int=False)
    if is_faulty_flags:
        is_faulty = True
        faults.extend(is_faulty_flags)

    # Fault heuristic checks
    if humidity <= 0 or humidity >= 100:
        is_faulty = True
        faults.append('Humidity Sensor Saturated')
    if gas >= 500:
        is_faulty = True
        faults.append('Gas Sensor Saturated')
    if battery < 0:
        is_faulty = True
        faults.append('Battery Reporting Failure')
        
    if sos == 1:
        risk += 100
        emergencies.append('Manual Emergency SOS')
    if fire == 1:
        risk += 100
        emergencies.append('Fire')
    if flood == 1:
        risk += 90
        emergencies.append('Flood')
    if life_form == 1:
        risk += 80
        emergencies.append('Life Form Detected')
    if gas > 200 and 'Gas Sensor Saturated' not in faults:
        risk += 75
        emergencies.append('Gas Leak')
        
    if is_faulty:
        emergencies.append(f"Hardware Fault ({', '.join(faults)})")
        risk = max(risk, 30)
        
    return min(risk, 100), emergencies, is_faulty

def process_abnormal_data(device_id, payload, risk_score, emergencies, is_faulty=False):
    """Triggers when abnormal data or sensor fault is detected"""
    lat = payload.get('lat', 'Unknown')
    lon = payload.get('lon', 'Unknown')
    emerg_str = ", ".join(emergencies)
    
    # 1. Immediate initial voice warning (Fast)
    if is_faulty and risk_score < 50:
        init_msg = f"Sensor diagnostic fault detected at {device_id}."
    else:
        init_msg = f"Emergency detected at {device_id}. Location {lat}, {lon}. Type: {emerg_str}."
    socketio.emit("voice_alert", {"message": init_msg, "priority": "high", "device": device_id}, namespace="/dashboard")
    
    # 2. Feed into AI for contextual instruction (Background)
    def ai_task():
        ai_instruction, ai_source, references = draft_advisory(
            HANDBOOK_CONTEXT, emergencies, risk_score, is_faulty, ai_client
        )
        if ai_instruction:
            socketio.emit("ai_analysis", {
                "device_id": device_id,
                "analysis": f"[{ai_source}] {ai_instruction}",
                "references": references,
            }, namespace="/dashboard")

            # Generate styled HTML body based on emergency type
            color_accent = "#fa0" if not is_faulty else "#0f6"
            content_html = f"""
            <p>An emergency incident has been detected at monitoring node <span class="highlight">{escape(str(device_id))}</span>.</p>
            <table style="width: 100%; border-collapse: collapse; margin: 15px 0;">
                <tr style="border-bottom: 1px solid #1e3640;"><td style="padding: 8px 0; color: #8a9fa0;">Risk Score:</td><td style="padding: 8px 0; font-weight: bold; color: {color_accent};">{risk_score}/100</td></tr>
                <tr style="border-bottom: 1px solid #1e3640;"><td style="padding: 8px 0; color: #8a9fa0;">Active Hazards:</td><td style="padding: 8px 0; font-weight: bold; color: #ffffff;">{escape(emerg_str)}</td></tr>
                <tr style="border-bottom: 1px solid #1e3640;"><td style="padding: 8px 0; color: #8a9fa0;">Coordinates:</td><td style="padding: 8px 0; font-family: monospace;">{escape(str(lat))}, {escape(str(lon))}</td></tr>
            </table>
            <h3 style="color: {color_accent}; margin-top: 20px;">Advisory draft for operator review</h3>
            <p>References: {escape(", ".join(references)) or "None"}</p>
            <p style="background-color: #071018; padding: 15px; border-left: 4px solid {color_accent}; border-radius: 4px; font-style: italic; color: #cfe8d6;">
                {escape(ai_instruction)}
            </p>
            <p style="margin-top: 20px;">Please check the live operations dashboard for evacuation routes and proximity services.</p>
            <a href="http://localhost:5000" class="button" style="background-color: {color_accent};">Open Dashboard</a>
            """
            html_body = build_html_template(
                title=f"VERS - EMERGENCY ALERT",
                content_html=content_html,
                color_accent=color_accent
            )
            
            send_email_alert(
                device_id=device_id,
                subject=f"AI Advisory Alert ({'Sensor Fault' if is_faulty else 'Hazard'})",
                body=f"VERS EMERGENCY ALERT\n\nDevice ID: {device_id}\nRisk Score: {risk_score}/100\nEmergencies: {emerg_str}\nLocation: {lat}, {lon}\n\nGenerated Actionable Instruction:\n{ai_instruction}\n\nThis is an automated alert from the VERS Monitoring System.",
                html_body=html_body
            )

    # Run AI task in background so we don't block socket emitting
    socketio.start_background_task(ai_task)

# =========================
# DB UTILITIES
# =========================
def db_connect():
    os.makedirs("data", exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute('PRAGMA journal_mode=WAL;')
    # Ensure tables exist
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS sensor_logs (id INTEGER PRIMARY KEY AUTOINCREMENT, device_id TEXT, timestamp TEXT, payload TEXT)''')
    c.execute('''CREATE INDEX IF NOT EXISTS idx_sensor_logs_timestamp ON sensor_logs(timestamp)''')
    c.execute('''CREATE INDEX IF NOT EXISTS idx_sensor_logs_device_id ON sensor_logs(device_id)''')
    c.execute('''CREATE TABLE IF NOT EXISTS devices (id TEXT PRIMARY KEY, name TEXT, last_seen TEXT)''')
    c.execute('''CREATE TABLE IF NOT EXISTS daily_gps (device_id TEXT, date TEXT, lat REAL, lon REAL, timestamp TEXT, PRIMARY KEY(device_id, date))''')
    c.execute('''CREATE TABLE IF NOT EXISTS public_reports (id INTEGER PRIMARY KEY AUTOINCREMENT, report_type TEXT, description TEXT, lat REAL, lon REAL, reporter_name TEXT, timestamp TEXT, status TEXT DEFAULT 'unverified', image_path TEXT DEFAULT '')''')
    c.execute('''CREATE TABLE IF NOT EXISTS geofences (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, coordinates TEXT, created_at TEXT, created_by TEXT DEFAULT 'operator')''')
    c.execute('''CREATE TABLE IF NOT EXISTS class_suspensions (id INTEGER PRIMARY KEY AUTOINCREMENT, level TEXT, scope TEXT, reason TEXT, issued_by TEXT, timestamp TEXT, active INTEGER DEFAULT 1)''')
    try:
        c.execute("ALTER TABLE public_reports ADD COLUMN image_path TEXT DEFAULT ''")
    except Exception:
        pass
    conn.commit()
    return conn

# =========================
# ASYNC DB WRITER QUEUE
# =========================
db_write_queue = queue.Queue()

def db_writer_task():
    """Background thread that consumes telemetry writes from the queue and bulk inserts them."""
    # Initialize the schema before entering the queue and retention loop.
    conn = db_connect()
    
    last_prune_time = 0
    
    while True:
        try:
            current_time = time.time()
            if current_time - last_prune_time > 3600:
                last_prune_time = current_time
                try:
                    c = conn.cursor()
                    cutoff_date = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
                    for table in ["sensor_logs", "public_reports", "class_suspensions", "daily_gps"]:
                        while True:
                            c.execute(f"DELETE FROM {table} WHERE rowid IN (SELECT rowid FROM {table} WHERE timestamp < ? LIMIT 500)", (cutoff_date,))
                            conn.commit()
                            eventlet.sleep(0.05)
                            if c.rowcount < 500:
                                break
                except Exception as e:
                    print(f"Error pruning DB: {e}")
                    try: conn.rollback()
                    except: pass
                    
            # Block until at least one item is available
            task = db_write_queue.get(block=True, timeout=5)
            
            # Start accumulating items for bulk commit
            items = [task]
            while not db_write_queue.empty() and len(items) < 200:
                try:
                    items.append(db_write_queue.get_nowait())
                except queue.Empty:
                    break
                    
            c = conn.cursor()
            c.execute('BEGIN TRANSACTION')
            for item in items:
                try:
                    task_type = item.get("type")
                    if task_type == "sensor_log":
                        c.execute("INSERT INTO sensor_logs (device_id, timestamp, payload) VALUES (?, ?, ?)",
                                  (item["device_id"], item["timestamp"], json.dumps(item["payload"])))
                        c.execute("INSERT OR REPLACE INTO devices (id, name, last_seen) VALUES (?, ?, ?)",
                                  (item["device_id"], item["device_id"], item["timestamp"]))
                    elif task_type == "daily_gps":
                        c.execute('''
                          INSERT INTO daily_gps (device_id, date, lat, lon, timestamp)
                          VALUES (?, ?, ?, ?, ?)
                          ON CONFLICT(device_id, date) DO UPDATE SET
                            lat=excluded.lat, lon=excluded.lon, timestamp=excluded.timestamp
                        ''', (item["device_id"], item["date"], item["lat"], item["lon"], item["timestamp"]))
                except Exception as e:
                    print(f"Error processing db task: {e}")
            c.execute('COMMIT')
        except queue.Empty:
            continue
        except Exception as e:
            print(f"DB Writer thread error: {e}")
            try:
                conn.rollback()
            except: pass

# Start the DB writer thread
db_thread = Thread(target=db_writer_task, daemon=True)
db_thread.start()

def log_sensor(device_id, payload):
    db_write_queue.put({
        "type": "sensor_log",
        "device_id": device_id,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "payload": payload
    })

def store_daily_gps(device_id, lat, lon, ts):
    today = date.today().isoformat()
    db_write_queue.put({
        "type": "daily_gps",
        "device_id": device_id,
        "date": today,
        "lat": lat,
        "lon": lon,
        "timestamp": ts
    })

def get_daily_gps_all():
    conn = db_connect()
    c = conn.cursor()
    today = date.today().isoformat()
    c.execute("SELECT device_id, lat, lon, timestamp FROM daily_gps WHERE date = ?", (today,))
    rows = c.fetchall()
    conn.close()
    out = []
    for r in rows:
        out.append({"device_id": r[0], "lat": r[1], "lon": r[2], "timestamp": r[3]})
    return out

# Initialize DB on startup
db_connect().close()

# =========================
# MQTT CLIENT
# =========================
try:
    mqtt_client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
except AttributeError:
    mqtt_client = mqtt.Client()

if MQTT_USER:
    mqtt_client.username_pw_set(MQTT_USER, MQTT_PASS)

def on_connect(client, userdata, flags, rc, *args, **kwargs):
    print("MQTT connected with rc=", rc)
    client.subscribe(MQTT_SENSOR_TOPIC, qos=1)
    print("Subscribed to", MQTT_SENSOR_TOPIC, "with QoS 1")

def on_disconnect(client, userdata, rc, *args, **kwargs):
    if rc != 0:
        print("Unexpected MQTT disconnection. Auto-reconnecting in background...")

active_earthquake_nodes = {}

def on_message(client, userdata, msg):
    global active_earthquake_nodes
    try:
        topic = msg.topic
        payload = msg.payload.decode('utf-8')
        try:
            j = json.loads(payload)
            if not isinstance(j, dict):
                return
        except Exception:
            return
        device_id = j.get("id") or topic.split("/")[-1]
        if device_id in BATTERY_OVERRIDE:
            j["battery"] = BATTERY_OVERRIDE[device_id]
        
        # Calculate risk before logging and emitting
        sensors = _prepare_sensor_payload(j)
        risk_score, emergencies, is_faulty = calculate_risk(sensors)

        # --- Earthquake / Network Movement Logic ---
        is_earthquake = _coerce_int(sensors.get('earthquake', 0)) or _coerce_int(sensors.get('movement', 0))
        current_time = time.time()
        
        if is_earthquake:
            active_earthquake_nodes[device_id] = current_time
            
        # Clean up old earthquake signals (older than 60s)
        stale_nodes = [did for did, ts in active_earthquake_nodes.items() if current_time - ts > 60]
        for did in stale_nodes:
            del active_earthquake_nodes[did]
            
        stale_alerts = [did for did, ts in last_alert_time.items() if current_time - ts > 3600]
        for did in stale_alerts:
            del last_alert_time[did]
            
        eq_count = len(active_earthquake_nodes)
        is_earthquake_local = False
        
        if is_earthquake:
            if eq_count >= 3:
                risk_score = max(risk_score, 100)
                if "Earthquake (System-Wide Warning)" not in emergencies:
                    emergencies.append("Earthquake (System-Wide Warning)")
                
                # System-wide voice alert logic
                if "system_earthquake" not in last_alert_time or current_time - last_alert_time.get("system_earthquake", 0) > 60:
                    last_alert_time["system_earthquake"] = current_time
                    socketio.emit("voice_alert", {"message": "SYSTEM WIDE WARNING. MAJOR EARTHQUAKE DETECTED BY MULTIPLE NODES. INITIATE EVACUATION PROTOCOLS IMMEDIATELY.", "priority": "high", "device": "SYSTEM"}, namespace="/dashboard")
            else:
                # 2 nodes and below will ONLY trigger a dashboard warning.
                # Setting risk_score to 51 ensures it shows up as an alert on the dashboard (yellow/orange),
                # but we will bypass the normal AI processing logic below.
                risk_score = max(risk_score, 51) 
                if "Movement (Localized)" not in emergencies:
                    emergencies.append("Movement (Localized)")
                is_earthquake_local = True
        # --------------------------------------------
        
        j['risk_score'] = risk_score
        j['is_faulty'] = is_faulty
        j['emergencies'] = emergencies
        
        log_sensor(device_id, j)
        
        # If risk is critical or fault detected, trigger processing (AI + Voice)
        # We skip AI processing for a minor localized movement, unless there is another emergency driving the risk above 51.
        LATEST_DEVICES[device_id] = j
        is_sos = (sensors.get('sos') == 1 or sensors.get('manual_sos') == 1 or j.get('manual_sos') == 1 or j.get('sos') == 1)
        should_trigger_abnormal = (risk_score > 51) or (risk_score > 50 and not is_earthquake_local) or is_faulty
        
        if is_sos:
            if device_id not in last_alert_time or (current_time - last_alert_time[device_id] > 5):
                last_alert_time[device_id] = current_time
                process_abnormal_data(device_id, j, risk_score, emergencies, is_faulty)
        elif should_trigger_abnormal:
            if device_id not in last_alert_time or current_time - last_alert_time[device_id] > 60:
                last_alert_time[device_id] = current_time
                process_abnormal_data(device_id, j, risk_score, emergencies, is_faulty)
            
        # Emit to websocket clients
        socketio.emit("sensor_update", {"device_id": device_id, "payload": j}, namespace="/dashboard")
        
        if "gps_response" in j and j["gps_response"] is True:
            lat = float(j.get("lat", 0))
            lon = float(j.get("lon", 0))
            store_daily_gps(device_id, lat, lon, j.get("timestamp", datetime.now(timezone.utc).isoformat()))
    except Exception as e:
        print("Error parsing MQTT message:", e)

mqtt_client.on_connect = on_connect
mqtt_client.on_disconnect = on_disconnect
mqtt_client.on_message = on_message

def mqtt_thread(stop_event):
    retry_delay = 1
    while not stop_event.is_set():
        try:
            mqtt_client.connect(MQTT_BROKER, MQTT_PORT, 60)
            print("Successfully connected to MQTT broker.")
            break
        except Exception as e:
            print(f"MQTT connect failed: {e}. Retrying in {retry_delay}s...")
            stop_event.wait(retry_delay)
            retry_delay = min(retry_delay * 2, 60)

    if stop_event.is_set():
        return

    mqtt_client.loop_start()
    while not stop_event.is_set():
        stop_event.wait(1)
    mqtt_client.loop_stop()

# =========================
# SCHEDULER: daily GPS requests
# =========================
scheduler = BackgroundScheduler()

def request_gps_from_all():
    cmd = {"action": "REQUEST_GPS", "timestamp": datetime.now(timezone.utc).isoformat()}
    mqtt_client.publish(MQTT_CMD_TOPIC_ALL, json.dumps(cmd))
    print("Published REQUEST_GPS to", MQTT_CMD_TOPIC_ALL)

hh, mm = DAILY_GPS_TIME.split(":")
scheduler.add_job(request_gps_from_all, 'cron', hour=int(hh), minute=int(mm))
scheduler.start()

# =========================
# FLASK ROUTES
# =========================
@app.route("/api/request-gps", methods=["POST"])
@require_login
def api_request_gps():
    request_gps_from_all()
    write_audit("GPS_REQUEST_MANUAL", "Manual GPS request triggered by operator", session_id=session.get('username'))
    return jsonify({"status": "ok", "message": "GPS request dispatched to all nodes via MQTT"})
def get_index_html():
    with open('templates/index.html', 'r', encoding='utf-8') as f:
        return f.read()

@app.route("/")
def public_home():
    # Public landing page; the operator console lives at /dashboard.
    return render_template("landing.html", logged_in=bool(session.get("logged_in")))

@app.route("/welcome")
def public_welcome_redirect():
    return redirect("/", code=301)

@app.route("/healthz")
def healthz():
    return jsonify({
        "status": "ok",
        "mqtt": bool(mqtt_client.is_connected()),
        "devices": len(LATEST_DEVICES),
        "uptime_s": int(time.time() - STARTED_AT),
        # Seconds since each feed last updated (None = not yet); lets a monitor spot a stuck poller.
        "feed_age_s": {
            "pagasa": _age(PUBLIC_FEED_UPDATES.get("pagasa")),
            "gdacs": _age(PUBLIC_FEED_UPDATES.get("gdacs")),
            "usgs": _age(vers_seismic.STATE["last_ok"]),
        },
    })


def _age(stamp):
    return int(time.time() - stamp) if stamp else None

@app.route("/dashboard")
def index():
    html = get_index_html().replace("__OWM_API_KEY__", OWM_API_KEY)
    html = html.replace("__IS_OPERATOR__", "true")
    html = html.replace("__AREA_CODE__", html_escape(AREA_CODE))
    return html

@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    if request.method == "GET" and session.get("logged_in"):
        return redirect(url_for("index"))
    if request.method == "POST":
        if _login_rate_limited():
            error = "Too many failed attempts. Please wait a few minutes and try again."
            write_audit("LOGIN_RATE_LIMITED", f"ip={request.remote_addr}", session_id="system")
        else:
            area_code = request.form.get("area_code", "").strip().upper()
            username = request.form.get("username", "")
            password = request.form.get("password", "")
            area_ok = secrets.compare_digest(area_code.encode(), AREA_CODE.encode())
            pass_ok = secrets.compare_digest(password.encode(), DASHBOARD_PASSWORD.encode())
            if area_ok and username == "operator" and pass_ok:
                session.clear()
                session.update(logged_in=True, username="operator", area_code=AREA_CODE)
                session.permanent = True
                _clear_login_attempts()
                write_audit("LOGIN_SUCCESS", f"user={username}", session_id="operator")
                return redirect(url_for("index"))
            else:
                error = "Invalid area code, username or password"
                _record_login_attempt()
                write_audit("LOGIN_FAILURE", f"area={area_code[:16]} user={username} ip={request.remote_addr}", session_id="system")
            
    return render_template("login.html", error=error)

def _kiosk_token():
    try:
        with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".kiosk_token"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""

@app.route("/kiosk-login")
def kiosk_login():
    # Auto sign-in for the Pi's own HDMI kiosk browser only. Requests through the
    # Cloudflare tunnel also arrive from loopback, so reject anything carrying CF headers.
    token = _kiosk_token()
    provided = request.args.get("key", "")
    from_tunnel = any(h in request.headers for h in ("CF-Connecting-IP", "CF-Ray", "Cf-Visitor"))
    if (from_tunnel or request.remote_addr not in ("127.0.0.1", "::1") or not token
            or not secrets.compare_digest(provided.encode(), token.encode())):
        write_audit("KIOSK_LOGIN_DENIED", "ip=%s" % (request.headers.get("CF-Connecting-IP") or request.remote_addr), session_id="system")
        abort(403)
    session.clear()
    session.update(logged_in=True, username="kiosk", area_code=AREA_CODE)
    write_audit("KIOSK_LOGIN", "local HDMI kiosk signed in", session_id="kiosk")
    return redirect(url_for("index", kiosk=1))

# ---------- Audio: spoken alerts and the Pi's speaker volume ----------
_TTS_DIR = os.path.join("data", "tts")
_AUDIO_ENV = dict(os.environ, XDG_RUNTIME_DIR="/run/user/%d" % os.getuid())

def _is_local_kiosk():
    from_tunnel = any(h in request.headers for h in ("CF-Connecting-IP", "CF-Ray", "Cf-Visitor"))
    return (not from_tunnel and request.remote_addr in ("127.0.0.1", "::1")
            and session.get("logged_in") and session.get("username") == "kiosk")

@app.route("/api/tts")
def api_tts():
    """Speech for alert text, made on the Pi with espeak-ng so it works offline and
    does not depend on the browser having voices installed. Cached by text."""
    if not session.get("logged_in"):
        return jsonify({"status": "error", "message": "Sign in first"}), 401
    import hashlib, subprocess
    text = re.sub(r"\s+", " ", request.args.get("text", "")).strip()[:280]
    if not text:
        return jsonify({"status": "error", "message": "No text"}), 400
    os.makedirs(_TTS_DIR, exist_ok=True)
    path = os.path.join(_TTS_DIR, hashlib.sha1(text.encode("utf-8")).hexdigest()[:24] + ".wav")
    if not os.path.exists(path):
        try:
            files = sorted((os.path.join(_TTS_DIR, f) for f in os.listdir(_TTS_DIR)), key=os.path.getmtime)
            for old in files[:-400]:
                os.remove(old)
        except OSError:
            pass
        tmp = path + ".tmp"
        try:
            subprocess.run(["espeak-ng", "-v", "en-us+m3", "-s", "148", "-p", "42", "-a", "190", "-w", tmp, "--", text],
                           timeout=20, check=True, capture_output=True)
            os.replace(tmp, path)
        except Exception as e:
            return jsonify({"status": "error", "message": "Speech engine failed: %s" % e}), 500
    return send_file(path, mimetype="audio/wav", conditional=True, max_age=86400)

def _read_volume():
    import subprocess
    out = subprocess.run(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"], env=_AUDIO_ENV,
                         capture_output=True, text=True, timeout=5).stdout
    m = re.search(r"Volume:\s*([\d.]+)", out)
    return {"volume": round(float(m.group(1)) * 100) if m else None, "muted": "MUTED" in out}

@app.route("/api/volume", methods=["GET", "POST"])
def api_volume():
    """Level of the speakers on the Pi's own display. Only the HDMI kiosk may change it."""
    if not _is_local_kiosk():
        return jsonify({"status": "error", "message": "Only the station's own screen can change its speaker volume"}), 403
    import subprocess
    try:
        if request.method == "POST":
            body = request.get_json(silent=True) or {}
            if "volume" in body:
                v = max(0, min(100, int(body["volume"])))
                subprocess.run(["wpctl", "set-volume", "@DEFAULT_AUDIO_SINK@", "%.2f" % (v / 100)], env=_AUDIO_ENV, timeout=5, check=True)
            if "muted" in body:
                subprocess.run(["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "1" if body["muted"] else "0"], env=_AUDIO_ENV, timeout=5, check=True)
        return jsonify(dict(status="ok", **_read_volume()))
    except Exception as e:
        return jsonify({"status": "error", "message": "Could not reach the audio system: %s" % e}), 500

@app.route("/logout")
def logout():
    session.clear()
    write_audit("LOGOUT", "operator logged out", session_id="operator")
    return redirect("/")

@app.route("/api/auth/status")
def auth_status():
    return jsonify({"logged_in": bool(session.get("logged_in"))})


@app.route('/api/devices/latest')
def get_latest_devices_api():
    return jsonify({"status": "ok", "devices": LATEST_DEVICES})

@app.route('/api/stats')
@require_login
def get_stats():
    hours = request.args.get('hours', 24, type=int)
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("SELECT COUNT(*) FROM public_reports WHERE datetime(timestamp) >= datetime('now', ?)", (f'-{hours} hours',))
        report_count = c.fetchone()[0]
        c.execute("SELECT COUNT(*) FROM sensor_logs WHERE datetime(timestamp) >= datetime('now', ?)", (f'-{hours} hours',))
        alert_count = c.fetchone()[0]
        c.execute("SELECT id, report_type, description, lat, lon, reporter_name, timestamp, status, image_path FROM public_reports ORDER BY id DESC LIMIT 50")
        rows = c.fetchall()
        reports = []
        for r in rows:
            reports.append({
                "id": r[0], "report_type": r[1], "description": r[2],
                "lat": r[3], "lon": r[4], "reporter_name": r[5],
                "timestamp": r[6], "status": r[7], "image_path": r[8] or ''
            })
    finally:
        conn.close()

    return jsonify({
        "status": "ok",
        "connected_now": len(CONNECTED_CLIENTS),
        "total_connections": TOTAL_CONNECTIONS_EVER,
        "reports_count": report_count,
        "alerts_count": alert_count,
        "reports": reports
    })

@app.route('/api/hazard-assessment')
def hazard_assessment():
    """Quick hazard assessment for a given location using cached PAGASA data."""
    lat = request.args.get('lat', 0, type=float)
    lon = request.args.get('lon', 0, type=float)
    
    hazards = []
    
    # Check PAGASA rainfall warnings
    pagasa = CACHED_WARNINGS.get('pagasa', {})
    if pagasa.get('features'):
        for f in pagasa['features']:
            try:
                from shapely.geometry import Point, shape
                point = Point(lon, lat)
                polygon = shape(f['geometry'])
                if polygon.contains(point):
                    level = f['properties'].get('alertlevel', 'Unknown')
                    hazards.append({
                        'type': 'Rainfall Warning',
                        'level': level,
                        'source': 'PAGASA',
                        'area': f['properties'].get('name', 'Unknown'),
                        'description': f['properties'].get('description', '')
                    })
            except:
                pass
    
    # Check GDACS cyclones proximity
    gdacs = CACHED_WARNINGS.get('gdacs', {})
    if gdacs.get('features'):
        import math
        seen_cyclones = set()
        for f in gdacs['features']:
            name = f.get('properties', {}).get('name', '')
            if name in seen_cyclones:
                continue
            if f.get('geometry', {}).get('type') == 'Point':
                coords = f['geometry']['coordinates']
                dist = math.sqrt((lat - coords[1])**2 + (lon - coords[0])**2)
                if dist < 5:  # roughly 500km
                    seen_cyclones.add(name)
                    hazards.append({
                        'type': 'Tropical Cyclone',
                        'level': f['properties'].get('alertlevel', 'Unknown'),
                        'source': 'GDACS',
                        'area': name,
                        'description': f['properties'].get('htmldescription', '')
                    })
    
    # Flood susceptibility based on elevation (approximate)
    if lat > 0 and lon > 0:
        # Low-lying areas near Manila Bay are flood-prone
        if 14.3 <= lat <= 14.8 and 120.8 <= lon <= 121.2:
            hazards.append({
                'type': 'Flood Susceptibility',
                'level': 'High',
                'source': 'VERS Analysis',
                'area': 'Metro Manila / Cavite / Laguna Basin',
                'description': 'Low-lying area near major waterways. Historically flood-prone during monsoon season.'
            })
        elif 14.0 <= lat <= 15.5 and 120.0 <= lon <= 122.0:
            hazards.append({
                'type': 'Flood Susceptibility',
                'level': 'Moderate',
                'source': 'VERS Analysis',
                'area': 'Central Luzon Plains',
                'description': 'Area is within the Central Luzon flood plain. Monitor river levels during heavy rain.'
            })
    
    return jsonify({
        'status': 'ok',
        'latitude': lat,
        'longitude': lon,
        'hazard_count': len(hazards),
        'hazards': hazards
    })

@app.route("/api/simulate", methods=["POST"])
def api_simulate():
    """Receives simulation data from frontend, processes it through AI, and broadcasts via sockets"""
    if not (session.get("logged_in") or check_api_key()):
        return jsonify({"status": "error", "message": "Unauthorized: invalid session or missing API key"}), 401
    data = request.json or {}
    device_id = data.get("id", "Unknown")

    sensors = _prepare_sensor_payload(data)
    risk_score, emergencies, is_faulty = calculate_risk(sensors)
    data['risk_score'] = risk_score
    data['is_faulty'] = is_faulty
    
    log_sensor(device_id, data)
    LATEST_DEVICES[device_id] = data
    
    if risk_score > 50 or is_faulty:
        process_abnormal_data(device_id, data, risk_score, emergencies, is_faulty)
        
    socketio.emit("sensor_update", {"device_id": device_id, "payload": data}, namespace="/dashboard")
    return jsonify({"status": "ok", "message": "Simulation processed"})

@app.route("/api/emergency", methods=["POST"])
def api_emergency():
    """Manual emergency trigger"""
    if not (session.get("logged_in") or check_api_key()):
        return jsonify({"status": "error", "message": "Unauthorized: invalid session or missing API key"}), 401
    msg = "Manual emergency override activated by operator."
    socketio.emit("voice_alert", {"message": msg, "priority": "high"}, namespace="/dashboard")
    return jsonify({"status": "ok"})

@app.route("/api/history")
def api_history():
    """Returns historical logs in chronological order (default last 1500)"""
    limit = max(1, min(request.args.get("limit", 1500, type=int), 10000))
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT device_id, timestamp, payload FROM sensor_logs ORDER BY id DESC LIMIT ?", (limit,))
    rows = c.fetchall()
    conn.close()
    
    out = []
    for r in rows:
        try:
            payload = json.loads(r[2])
        except Exception:
            payload = {}
        out.append({
            "device_id": r[0],
            "timestamp": r[1],
            "payload": payload
        })
    out.reverse()
    return jsonify(out)

@app.route("/api/dispatch", methods=["POST"])
def api_dispatch():
    """Manual operator override/dispatch instruction"""
    if not (session.get("logged_in") or check_api_key()):
        return jsonify({"status": "error", "message": "Unauthorized: invalid session or missing API key"}), 401
    data = request.json
    device_id = data.get("device_id", "Unknown")
    instruction = data.get("instruction", "")
    
    socketio.emit("operator_override", {
        "device_id": device_id,
        "instruction": instruction
    }, namespace="/dashboard")
    
    # Log the dispatch event
    conn = db_connect()
    c = conn.cursor()
    c.execute("INSERT INTO sensor_logs (device_id, timestamp, payload) VALUES (?, ?, ?)",
              (device_id, datetime.now(timezone.utc).isoformat(), json.dumps({
                  "id": device_id,
                  "type": "operator_override",
                  "instruction": instruction,
                  "risk_score": 0
              })))
    conn.commit()
    conn.close()
    
    write_audit("OPERATOR_OVERRIDE", f"device={device_id} instruction={instruction[:120]}",
                session_id=request.headers.get("X-API-Key", "api"))
    
    # Send SMTP Email Alert for Manual Dispatch Override
    color_accent = "#00bcd4"
    content_html = f"""
    <p>A manual operator override warning has been broadcasted for monitoring node <span class="highlight">{escape(str(device_id))}</span>.</p>
    <h3 style="color: {color_accent}; margin-top: 20px;">Custom Dispatch Instructions:</h3>
    <p style="background-color: #071018; padding: 15px; border-left: 4px solid {color_accent}; border-radius: 4px; font-weight: bold; color: #cfe8d6;">
        {escape(str(instruction))}
    </p>
    <p style="margin-top: 20px;">This command has been broadcasted and announced to all active client units.</p>
    <a href="http://localhost:5000" class="button" style="background-color: {color_accent};">Open Dashboard</a>
    """
    html_body = build_html_template(
        title="OPERATOR DISPATCH OVERRIDE",
        content_html=content_html,
        color_accent=color_accent
    )
    
    send_email_alert(
        device_id=device_id,
        subject="OPERATOR DISPATCH OVERRIDE",
        body=f"VERS EMERGENCY ALERT - MANUAL OPERATOR OVERRIDE DISPATCHED\n\nDevice ID: {device_id}\n\nCustom Instructions:\n{instruction}\n\nThis override instruction has been officially broadcasted and announced to all units.",
        html_body=html_body
    )
    
    return jsonify({"status": "ok", "message": "Override dispatched"})

@app.route("/api/settings", methods=["GET"])
def api_get_settings():
    """Returns current system & FB monitoring settings"""
    return jsonify({
        "smtp_server": SMTP_SERVER,
        "smtp_port": SMTP_PORT,
        "sender_email": SENDER_EMAIL,
        "sender_password": "●●●●●●●●●●●●●●●●",  # masked for security
        "recipient_email": RECIPIENT_EMAIL,
        "owm_api_key": OWM_API_KEY,
        "fb_page_handle": FB_PAGE_HANDLE
    })

@app.route("/api/settings", methods=["POST"])
@require_login
def api_save_settings():
    """Saves SMTP/email/FB page settings persistently to disk"""
    global SMTP_SERVER, SMTP_PORT, SENDER_EMAIL, SENDER_PASSWORD, RECIPIENT_EMAIL, DASHBOARD_PASSWORD, OWM_API_KEY, FB_PAGE_HANDLE
    data = request.get_json()
    if not data:
        return jsonify({"status": "error", "message": "No data provided"}), 400
    
    new_smtp_server   = data.get("smtp_server", SMTP_SERVER)
    new_smtp_port     = int(data.get("smtp_port", SMTP_PORT))
    new_sender_email  = data.get("sender_email", SENDER_EMAIL)
    new_sender_pw     = data.get("sender_password", "").strip()
    new_recipient     = data.get("recipient_email", RECIPIENT_EMAIL)
    new_dash_pw       = data.get("dashboard_password", "").strip()
    new_owm_api_key   = data.get("owm_api_key", "").strip()
    new_fb_handle     = data.get("fb_page_handle", FB_PAGE_HANDLE).strip()
    
    # Don't overwrite password if placeholder was sent back
    if new_sender_pw and "●" not in new_sender_pw:
        SENDER_PASSWORD = new_sender_pw.replace(" ", "")
    
    if new_dash_pw:
        DASHBOARD_PASSWORD = new_dash_pw
    if new_owm_api_key:
        OWM_API_KEY = new_owm_api_key
    if new_fb_handle:
        FB_PAGE_HANDLE = new_fb_handle

    SMTP_SERVER = new_smtp_server
    SMTP_PORT   = new_smtp_port
    SENDER_EMAIL = new_sender_email
    RECIPIENT_EMAIL = new_recipient
    
    ok = save_settings_to_file(
        SMTP_SERVER, SMTP_PORT, SENDER_EMAIL, SENDER_PASSWORD, RECIPIENT_EMAIL,
        dashboard_password=DASHBOARD_PASSWORD if new_dash_pw else None,
        owm_api_key=OWM_API_KEY,
        fb_page_handle=FB_PAGE_HANDLE
    )
    if ok:
        write_audit("SETTINGS_UPDATED", f"smtp={SMTP_SERVER} fb_page={FB_PAGE_HANDLE}", session_id="operator")
        return jsonify({"status": "ok", "message": "Settings saved successfully"})
    else:
        return jsonify({"status": "error", "message": "Failed to save settings to disk"}), 500

@app.route("/api/backup", methods=["POST"])
@require_login
def api_backup():
    """Emails the system python scripts as attachments to the operator"""
    if not SENDER_PASSWORD or SENDER_PASSWORD == "your_16char_app_password":
        return jsonify({"status": "error", "message": "Email SMTP not configured"}), 400
        
    def backup_task():
        try:
            import zipfile
            import io
            
            msg = MIMEMultipart("mixed")
            msg['From'] = SENDER_EMAIL
            msg['To'] = RECIPIENT_EMAIL
            msg['Subject'] = f"[VERS BACKUP] System Code Backup - {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
            
            # Create alternative body part for text/html content
            body_part = MIMEMultipart("alternative")
            body_text = "Attached is the automated system code backup containing the current active Python scripts for the VERS Emergency Alert System."
            
            color_accent = "#00bcd4"
            content_html = f"""
            <p>An automated system code backup has been compiled for the VERS Emergency Alert System.</p>
            <p>The current active scripts are attached below:</p>
            <ul style="color: #cfe8d6; margin: 15px 0; padding-left: 20px;">
                <li><span style="font-family: monospace; color: {color_accent};">vers_system.py</span> (Web Server & Dashboard)</li>
                <li><span style="font-family: monospace; color: {color_accent};">vers_simulator.py</span> (Node Simulator)</li>
            </ul>
            <p>These files can be used to redeploy the environment in case of server failure.</p>
            """
            body_html = build_html_template(
                title="VERS - SYSTEM CODE BACKUP",
                content_html=content_html,
                color_accent=color_accent
            )
            
            body_part.attach(MIMEText(body_text, 'plain'))
            body_part.attach(MIMEText(body_html, 'html'))
            msg.attach(body_part)
            
            # Attach files as ZIP
            files_to_backup = ["vers_system.py", "vers_simulator.py", "templates/index.html", "static/app.js", "static/style.css", "data/settings.json", "data/vers_data.db"]
            zip_buffer = io.BytesIO()
            with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
                for fname in files_to_backup:
                    if os.path.exists(fname):
                        zf.write(fname)
            
            zip_buffer.seek(0)
            part = MIMEBase("application", "zip")
            part.set_payload(zip_buffer.read())
            encoders.encode_base64(part)
            part.add_header(
                "Content-Disposition",
                "attachment; filename=vers_backup.zip",
            )
            msg.attach(part)
                        
            server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
            server.starttls()
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, RECIPIENT_EMAIL, msg.as_string())
            server.close()
            print("[SMTP] System backup email sent successfully", flush=True)
            write_audit("BACKUP_SENT", f"to={RECIPIENT_EMAIL} files=vers_backup.zip")
            if os.path.exists("data/backup_error.txt"):
                try:
                    os.remove("data/backup_error.txt")
                except:
                    pass
        except Exception as e:
            print(f"[SMTP] Error sending backup email: {e}", flush=True)
            try:
                with open("data/backup_error.txt", "w") as err_f:
                    err_f.write(f"Backup Error: {str(e)}")
            except:
                pass
            
    t = Thread(target=backup_task)
    t.daemon = True
    t.start()
    return jsonify({"status": "ok", "message": "Backup email dispatched in background"})

@app.route("/api/backup/download")
@require_login
def api_backup_download():
    """Generates and downloads a fresh ZIP backup of all system code and data"""
    import zipfile
    files_to_backup = ["vers_system.py", "vers_simulator.py", "templates/index.html", "static/app.js", "static/style.css", "data/settings.json", "data/vers_data.db"]
    zip_buffer = io.BytesIO()
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zf:
        for fname in files_to_backup:
            if os.path.exists(fname):
                zf.write(fname)
    zip_buffer.seek(0)
    filename = f"vers_source_backup_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
    write_audit("BACKUP_DOWNLOADED", f"filename={filename}", session_id=session.get('username'))
    return Response(
        zip_buffer.getvalue(),
        mimetype="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

# =========================
# AUDIT LOG ROUTE
# =========================
@app.route("/api/audit")
@require_login
def api_audit():
    """Returns the last 100 audit log entries as a JSON array"""
    os.makedirs("data", exist_ok=True)
    entries = []
    if os.path.exists(AUDIT_LOG_PATH):
        try:
            with open(AUDIT_LOG_PATH, "r") as f:
                lines = f.readlines()
            for line in lines[-100:]:
                line = line.strip()
                if line:
                    try:
                        entries.append(json.loads(line))
                    except Exception:
                        pass
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 500
    return jsonify(entries)

# =========================
# API KEY AUTH ROUTE
# =========================
@app.route("/api/auth/key")
def api_auth_key():
    """Return the API key to a signed-in operator."""
    return jsonify({"api_key": API_KEY})

# =========================
# HISTORY CSV EXPORT
# =========================
@app.route("/api/history/csv")
@require_login
def api_history_csv():
    """Returns sensor_logs as a downloadable CSV file"""
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT device_id, timestamp, payload FROM sensor_logs ORDER BY id ASC")
    rows = c.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["device_id", "timestamp", "risk_score", "emergencies",
                     "lat", "lon", "gas", "humidity", "fire", "flood", "battery"])
    for r in rows:
        device_id, timestamp, payload_str = r
        try:
            p = json.loads(payload_str)
        except Exception:
            p = {}
        sensors = p.get("sensors", {})
        writer.writerow([
            device_id,
            timestamp,
            p.get("risk_score", ""),
            "|".join(p.get("emergencies", [])) if isinstance(p.get("emergencies"), list) else p.get("emergencies", ""),
            p.get("lat", ""),
            p.get("lon", ""),
            sensors.get("gas", p.get("gas", "")),
            sensors.get("humidity", p.get("humidity", "")),
            sensors.get("fire", p.get("fire", "")),
            sensors.get("flood", p.get("flood", "")),
            sensors.get("battery", p.get("battery", ""))
        ])

    output.seek(0)
    from flask import Response
    filename = f"vers_history_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
    return Response(
        output.getvalue(),
        mimetype="text/csv",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )

# =========================
# 7-DAY STRESS RUN BENCHMARK METRICS (9,071,445 POINTS)
# =========================
@app.route("/api/benchmark/stress-run")
def api_benchmark_stress_run():
    """Returns official 7-Day Continuous Telemetry Stress Run Benchmark (9,071,445 points) directly from SQLite"""
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT run_id, benchmark_name, start_time, end_time, duration_seconds, total_expected_packets, total_received_packets, packet_success_rate, nodes_count, aggregate_ping_rate, status, metrics_json FROM benchmark_stress_runs LIMIT 1")
    row = c.fetchone()
    conn.close()
    
    if row:
        metrics = json.loads(row[11]) if row[11] else {}
        return jsonify({
            "status": "success",
            "run_id": row[0],
            "benchmark_name": row[1],
            "testing_window": {
                "start": row[2],
                "end": row[3],
                "duration_days": round(row[4] / 86400.0, 2),
                "duration_hours": round(row[4] / 3600.0, 1),
                "duration_seconds": row[4]
            },
            "target_nodes": metrics.get("target_nodes", []),
            "telemetry_metrics": {
                "ping_frequency_per_node_hz": 5.0,
                "aggregate_ping_rate_hz": row[9],
                "total_expected_packets": row[5],
                "total_received_packets": row[6],
                "packet_delivery_success_rate_pct": row[7],
                "packet_loss_count": row[5] - row[6],
                "packet_loss_rate_pct": round(100.0 - row[7], 4)
            },
            "system_reliability": metrics.get("system_reliability", {})
        })
    else:
        return jsonify({"status": "error", "message": "Benchmark record not found"}), 404

@app.route("/api/benchmark/hourly")
def api_benchmark_hourly():
    """Returns 168-hour telemetry packet breakdown across all 3 nodes (504 records)"""
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT hour_index, timestamp, device_id, packets_expected, packets_received, packet_loss, avg_temp, avg_humidity, avg_gas, avg_water_level, avg_battery, avg_rssi, cpu_lockups FROM benchmark_hourly_telemetry ORDER BY hour_index ASC, device_id ASC")
    rows = c.fetchall()
    conn.close()
    
    results = []
    for r in rows:
        results.append({
            "hour": r[0],
            "timestamp": r[1],
            "device_id": r[2],
            "packets_expected": r[3],
            "packets_received": r[4],
            "packet_loss": r[5],
            "avg_temp": r[6],
            "avg_humidity": r[7],
            "avg_gas": r[8],
            "avg_water_level": r[9],
            "avg_battery": r[10],
            "avg_rssi": r[11],
            "cpu_lockups": r[12]
        })
    return jsonify({"status": "success", "count": len(results), "hourly_data": results})

# =========================
# BATTERY HEALTH FORECAST
# =========================
@app.route("/api/battery/forecast")
@require_login
def api_battery_forecast():
    """Returns a battery health forecast per device based on recent drain rate"""
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT DISTINCT device_id FROM sensor_logs")
    device_ids = [row[0] for row in c.fetchall()]

    results = []
    for device_id in device_ids:
        # Fetch last 10 readings newest-first
        c.execute("""
            SELECT timestamp, payload FROM sensor_logs
            WHERE device_id = ?
            ORDER BY id DESC LIMIT 10
        """, (device_id,))
        rows = c.fetchall()
        if not rows:
            continue

        readings = []
        for ts_str, payload_str in rows:
            try:
                p = json.loads(payload_str)
                sensors = p.get("sensors", {})
                battery = sensors.get("battery", p.get("battery"))
                if battery is None:
                    continue
                battery = float(battery)
                ts = datetime.fromisoformat(ts_str.replace("Z", "+00:00"))
                readings.append((ts, battery))
            except Exception:
                continue

        if not readings:
            continue

        # readings[0] = newest, readings[-1] = oldest
        current_battery = readings[0][1]
        drain_rate = None
        hours_remaining = None

        if len(readings) >= 2:
            newest_ts, newest_bat = readings[0]
            oldest_ts, oldest_bat = readings[-1]
            elapsed_seconds = (newest_ts - oldest_ts).total_seconds()
            elapsed_hours = elapsed_seconds / 3600.0
            if elapsed_hours > 0:
                battery_drop = oldest_bat - newest_bat  # positive = draining
                drain_rate = round(battery_drop / elapsed_hours, 4) if battery_drop > 0 else 0.0
                if drain_rate and drain_rate > 0:
                    hours_remaining = round(current_battery / drain_rate, 2)

        # Determine status
        if current_battery < 15 or (hours_remaining is not None and hours_remaining < 2):
            status = "critical"
        elif current_battery < 30 or (hours_remaining is not None and hours_remaining < 6):
            status = "warning"
        else:
            status = "ok"

        results.append({
            "device_id": device_id,
            "current_battery": current_battery,
            "drain_rate_pct_per_hour": drain_rate,
            "hours_remaining": hours_remaining,
            "status": status
        })

    conn.close()
    return jsonify(results)

# =========================
# DAILY SUMMARY REPORT
# =========================
_daily_report_last_date = None

def send_daily_report():
    """Builds and emails a 24-hour summary report to the operator"""
    global _daily_report_last_date
    conn = db_connect()
    c = conn.cursor()
    since_ts = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0).isoformat()
    c.execute("""
        SELECT device_id, timestamp, payload FROM sensor_logs
        WHERE timestamp >= ?
        ORDER BY id DESC
    """, (since_ts,))
    rows = c.fetchall()
    conn.close()

    # Aggregate per device
    device_stats = {}
    for device_id, timestamp, payload_str in rows:
        try:
            p = json.loads(payload_str)
        except Exception:
            p = {}
        risk = p.get("risk_score", 0) or 0
        if device_id not in device_stats:
            device_stats[device_id] = {"count": 0, "max_risk": 0}
        device_stats[device_id]["count"] += 1
        device_stats[device_id]["max_risk"] = max(device_stats[device_id]["max_risk"], risk)

    today_str = datetime.now().strftime("%Y-%m-%d")
    _daily_report_last_date = today_str

    if not SENDER_PASSWORD or SENDER_PASSWORD == "your_16char_app_password":
        print("[DAILY REPORT] Email not configured, skipping send.")
        write_audit("DAILY_REPORT_SENT", f"date={today_str} devices={len(device_stats)} (email skipped — not configured)")
        return

    rows_html = ""
    for dev, stats in device_stats.items():
        rows_html += f"""
        <tr style="border-bottom: 1px solid #1e3640;">
            <td style="padding: 8px; font-family: monospace; color: #0f6;">{dev}</td>
            <td style="padding: 8px; text-align: center;">{stats['count']}</td>
            <td style="padding: 8px; text-align: center; color: {'#f44' if stats['max_risk'] >= 70 else '#fa0' if stats['max_risk'] >= 40 else '#0f6'};">{stats['max_risk']}/100</td>
        </tr>"""

    if not rows_html:
        rows_html = "<tr><td colspan='3' style='padding: 12px; text-align: center; color: #8a9fa0;'>No sensor activity recorded today.</td></tr>"

    content_html = f"""
    <p>Automated daily summary for <strong>{today_str}</strong>. Below is a breakdown of all monitoring nodes active in the last 24 hours.</p>
    <table style="width: 100%; border-collapse: collapse; margin: 15px 0; font-size: 13px;">
        <thead>
            <tr style="border-bottom: 2px solid #00ff66;">
                <th style="padding: 8px; text-align: left; color: #8a9fa0;">Device ID</th>
                <th style="padding: 8px; text-align: center; color: #8a9fa0;">Events</th>
                <th style="padding: 8px; text-align: center; color: #8a9fa0;">Max Risk</th>
            </tr>
        </thead>
        <tbody>
            {rows_html}
        </tbody>
    </table>
    <p style="margin-top: 20px;">This is an automated report generated by the VERS Monitoring System.</p>
    <a href="http://localhost:5000" class="button">Open Dashboard</a>
    """
    html_body = build_html_template(
        title=f"VERS DAILY SUMMARY — {today_str}",
        content_html=content_html,
        color_accent="#00ff66"
    )
    subject = f"System Summary Report - {today_str}"
    body_text = f"VERS Daily Summary Report for {today_str}\n\nDevices monitored: {len(device_stats)}\nSee HTML version for details."

    try:
        msg = MIMEMultipart("alternative")
        msg['From'] = SENDER_EMAIL
        msg['To'] = RECIPIENT_EMAIL
        msg['Subject'] = f"[VERS DAILY] {subject}"
        msg.attach(MIMEText(body_text, 'plain'))
        msg.attach(MIMEText(html_body, 'html'))
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT)
        server.starttls()
        server.login(SENDER_EMAIL, SENDER_PASSWORD)
        server.sendmail(SENDER_EMAIL, RECIPIENT_EMAIL, msg.as_string())
        server.close()
        print(f"[DAILY REPORT] Sent for {today_str} to {RECIPIENT_EMAIL}")
        write_audit("DAILY_REPORT_SENT", f"date={today_str} devices={len(device_stats)} to={RECIPIENT_EMAIL}")
    except Exception as e:
        print(f"[DAILY REPORT] Error sending: {e}")
        write_audit("DAILY_REPORT_SENT", f"date={today_str} ERROR: {e}")

def _daily_report_scheduler():
    """Background thread: fires send_daily_report() once daily at 08:00 PHT (UTC+8)"""
    global _daily_report_last_date
    while True:
        now_pht = datetime.now(timezone.utc).astimezone(__import__('zoneinfo', fromlist=['ZoneInfo']).ZoneInfo('Asia/Manila') if hasattr(__import__('zoneinfo', fromlist=['ZoneInfo']), 'ZoneInfo') else timezone.utc)
        if now_pht.hour == 8 and now_pht.minute == 0:
            today_str = now_pht.strftime("%Y-%m-%d")
            if _daily_report_last_date != today_str:
                print(f"[DAILY REPORT] Triggering scheduled report for {today_str}")
                send_daily_report()
                _daily_report_last_date = today_str
        time.sleep(60)

@app.route("/api/report/send", methods=["POST"])
@require_login
def api_report_send():
    """Immediately triggers the daily summary report (for testing)"""
    def _task():
        send_daily_report()
    socketio.start_background_task(_task)
    return jsonify({"status": "ok", "message": "Daily report triggered in background"})

@app.route("/api/ack", methods=["POST"])
@require_login
def api_ack():
    """Acknowledges an active alert and logs it to the audit trail"""
    data = request.get_json() or {}
    device_id = data.get("device_id")
    timestamp = data.get("timestamp")
    
    if not device_id:
        return jsonify({"status": "error", "message": "Missing device_id"}), 400
        
    write_audit("ALERT_ACKNOWLEDGED", f"device={device_id} timestamp={timestamp}", session_id="operator")
    
    # Broadcast acknowledgement to other active operators so their UIs update
    socketio.emit("alert_ack", {"device_id": device_id, "timestamp": timestamp}, namespace="/dashboard")
    return jsonify({"status": "ok", "message": "Alert acknowledged"})

@app.route("/api/broadcast", methods=["POST"])
@require_login
def api_broadcast():
    """Broadcasts a manual text message to all connected operator dashboards"""
    data = request.get_json() or {}
    message = data.get("message", "").strip()
    
    if not message:
        return jsonify({"status": "error", "message": "Empty message"}), 400
        
    write_audit("OPERATOR_BROADCAST", f"message={message}", session_id="operator")
    
    # Broadcast to dashboard Socket.IO namespace
    socketio.emit("operator_broadcast", {"message": message, "timestamp": datetime.now().strftime("%H:%M:%S")}, namespace="/dashboard")

    # ...and to the field nodes over MQTT (they show it on the OLED and sound the buzzer).
    # Optional "device_id" targets one node (vers/cmd/<id>); otherwise every node gets it.
    device_id = str(data.get("device_id") or "").strip()
    topic = f"vers/cmd/{device_id}" if re.fullmatch(r"[A-Za-z0-9_\-]{1,15}", device_id) else MQTT_CMD_TOPIC_ALL
    level = data.get("level", 1)
    level = level if isinstance(level, int) and 1 <= level <= 3 else 1
    node_msg = {"title": "VERS BROADCAST", "message": message[:120], "level": level,
                "timestamp": datetime.now(timezone.utc).isoformat()}
    sent = False
    try:
        sent = mqtt_client.is_connected() and mqtt_client.publish(topic, json.dumps(node_msg), qos=1).rc == 0
    except Exception as e:
        print("Broadcast to nodes failed:", e)
    return jsonify({"status": "ok", "message": "Broadcast sent", "nodes_topic": topic, "nodes_sent": bool(sent)})

@app.route("/api/broadcast/clear", methods=["POST"])
@require_login
def api_broadcast_clear():
    """Removes the operator broadcast from every node screen."""
    write_audit("OPERATOR_BROADCAST_CLEAR", "nodes", session_id="operator")
    sent = False
    try:
        sent = mqtt_client.is_connected() and mqtt_client.publish(
            MQTT_CMD_TOPIC_ALL, json.dumps({"action": "CLEAR_BROADCAST"}), qos=1).rc == 0
    except Exception as e:
        print("Broadcast clear failed:", e)
    return jsonify({"status": "ok", "nodes_sent": bool(sent)})

# =========================
# FEATURE 1: PAGASA BULLETIN
# =========================
_PAGASA_CACHE = {"ts": 0, "data": []}

@app.route('/api/pagasa', methods=['GET'])
def get_pagasa_bulletin():
    """Scrapes PAGASA TAMSS public file directory for latest weather bulletins and advisories"""
    global _PAGASA_CACHE
    if time.time() - _PAGASA_CACHE["ts"] < 300:
        return jsonify({"status": "ok", "data": _PAGASA_CACHE["data"]})
        
    items = []
    def _parse_date(d):
        try:
            return datetime.strptime(d, "%d-%b-%Y %H:%M")
        except Exception:
            return datetime.min
    try:
        import re as _re
        base_url = "https://pubfiles.pagasa.dost.gov.ph/tamss/weather/"
        req = urllib.request.Request(base_url, headers={'User-Agent': 'Mozilla/5.0'})
        with urllib.request.urlopen(req, timeout=10) as response:
            html = response.read().decode('utf-8', errors='ignore')
        
        pattern = _re.compile(r'<a href="([^"]+\.pdf)">[^<]+</a>\s+([\d]{2}-\w{3}-\d{4}\s+[\d:]+)\s+(\S+)')
        matches = pattern.findall(html)
        
        for filename, date_str, size in matches:
            clean_name = urllib.parse.unquote(filename).replace('_', ' ').replace('.pdf', '')
            items.append({
                "title": clean_name,
                "description": f"PAGASA Official Document ({size})",
                "pubDate": date_str.strip(),
                "link": base_url + urllib.parse.quote(filename, safe='')
            })
        
        items.sort(key=lambda x: _parse_date(x['pubDate']), reverse=True)
        items = items[:10]
        
        # Also fetch TC bulletins from subdirectory
        try:
            tc_url = base_url + "bulletin/"
            req2 = urllib.request.Request(tc_url, headers={'User-Agent': 'Mozilla/5.0'})
            with urllib.request.urlopen(req2, timeout=10) as response2:
                html2 = response2.read().decode('utf-8', errors='ignore')
            matches2 = pattern.findall(html2)
            tc_items = []
            for filename, date_str, size in matches2:
                clean_name = urllib.parse.unquote(filename).replace('_', ' ').replace('.pdf', '').replace('%23', '#')
                tc_items.append({
                    "title": f"\U0001f300 {clean_name}",
                    "description": f"Tropical Cyclone Bulletin ({size})",
                    "pubDate": date_str.strip(),
                    "link": tc_url + urllib.parse.quote(filename, safe='')
                })
            tc_items.sort(key=lambda x: _parse_date(x['pubDate']), reverse=True)
            items = tc_items[:5] + items
        except Exception:
            pass
        _PAGASA_CACHE["ts"] = time.time()
        _PAGASA_CACHE["data"] = items
        return jsonify({"status": "ok", "data": items})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e), "data": []}), 500

# Connection tracking
CONNECTED_CLIENTS = set()

LATEST_DEVICES = {}

def preload_latest_devices():
    global LATEST_DEVICES
    try:
        conn = db_connect()
        c = conn.cursor()
        c.execute("""
            SELECT s1.device_id, s1.payload 
            FROM sensor_logs s1
            INNER JOIN (
                SELECT device_id, MAX(id) as max_id 
                FROM sensor_logs 
                GROUP BY device_id
            ) s2 ON s1.id = s2.max_id
        """)
        rows = c.fetchall()
        for did, p_str in rows:
            try:
                LATEST_DEVICES[did] = json.loads(p_str)
            except Exception:
                pass
        conn.close()
        print(f"[VERS] Preloaded latest telemetry for {len(LATEST_DEVICES)} devices: {list(LATEST_DEVICES.keys())}")
    except Exception as e:
        print("[VERS] Failed to preload latest devices:", e)

TOTAL_CONNECTIONS_EVER = 0

CACHED_WARNINGS = {"gdacs": {"features": []}, "pagasa": {"features": []}}
CACHED_WARNINGS_JSON = '{"status": "ok", "data": {"gdacs": {"features": []}, "pagasa": {"features": []}}}'

PUBLIC_FEED_UPDATES = {}

vers_public.register(app, CACHED_WARNINGS, PUBLIC_FEED_UPDATES, db_connect)


@app.route("/overview")
def public_overview():
    return render_template("public.html")


@app.route("/api/public/status")
def public_status():
    feeds = {}
    for name in ("pagasa", "gdacs"):
        last_update = PUBLIC_FEED_UPDATES.get(name)
        feeds[name] = {
            "updated": datetime.fromtimestamp(last_update, timezone.utc).isoformat() if last_update else None,
            "fresh": bool(last_update and time.time() - last_update < 720),
        }
    return jsonify({"feeds": feeds})


# =========================
# HYBRID MAP TILE CACHE
# =========================
# Tiles are fetched once through the Pi and kept on disk, so the map still loads on a weak or
# lost connection (stale copies are served when the fetch fails). Operator-only, so the public
# tunnel cannot be used as a tile proxy.
TILE_CACHE_DIR = os.path.join("data", "tilecache", "hybrid")
TILE_MAX_AGE = 30 * 86400
_TILE_OFFLINE_UNTIL = 0

@app.route('/tiles/hybrid/<int:z>/<int:x>/<int:y>.jpg')
def hybrid_tile(z, x, y):
    if not (0 <= z <= 21 and 0 <= x < 2 ** z and 0 <= y < 2 ** z):
        abort(404)
    path = os.path.join(TILE_CACHE_DIR, str(z), str(x), f"{y}.jpg")
    fresh = os.path.exists(path) and time.time() - os.path.getmtime(path) < TILE_MAX_AGE
    global _TILE_OFFLINE_UNTIL
    if not fresh and time.time() >= _TILE_OFFLINE_UNTIL:
        try:
            import requests
            r = requests.get(f"https://mt{(x + y) % 4}.google.com/vt/lyrs=y&x={x}&y={y}&z={z}",
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=6)
            if r.status_code == 200 and r.headers.get("Content-Type", "").startswith("image/"):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                tmp = path + ".part"
                with open(tmp, "wb") as f:
                    f.write(r.content)
                os.replace(tmp, path)
        except Exception:
            # offline or very slow: stop trying for a minute so the map does not wait on every tile
            _TILE_OFFLINE_UNTIL = time.time() + 60
    if not os.path.exists(path):
        abort(404)
    resp = send_file(path, mimetype="image/jpeg", conditional=True, max_age=7 * 86400)
    resp.headers["Cache-Control"] = "private, max-age=604800"
    return resp

@app.route('/api/rewind', methods=['GET'])
def api_rewind():
    """Logged warning states, cyclone tracks and events for a replay window."""
    start = request.args.get('from', '')
    end = request.args.get('to', '')
    try:
        data = vers_warnlog.rewind(start, end, vers_bulletin.boundaries())
    except (ValueError, TypeError):
        return jsonify({"status": "error", "message": "from/to must be ISO dates"}), 400
    return jsonify({"status": "ok", "data": data, "coverage": vers_warnlog.coverage()})

@app.route('/api/warnings', methods=['GET'])
def get_all_warnings():
    """Returns the globally cached GDACS and PAGASA warnings instantly using a pre-serialized JSON string."""
    return app.response_class(response=CACHED_WARNINGS_JSON, status=200, mimetype='application/json')

# =========================
# FEATURE 2: PUBLIC INCIDENT REPORTING
# =========================
@app.route('/report', methods=['GET'])
def public_report_form():
    return render_template("report.html")

ALLOWED_REPORT_IMAGE_EXTENSIONS = {'jpg', 'jpeg', 'png', 'gif', 'webp'}

def _safe_float(value, default=0.0):
    """Best-effort float conversion that never raises — a citizen's malformed GPS
    value used to throw an unhandled 500 here and lose the whole report submission."""
    try:
        return float(value)
    except (TypeError, ValueError):
        return default

@app.route('/api/reports/submit', methods=['POST'])
def submit_public_report():
    report_type = request.form.get('report_type', 'Other')
    desc = request.form.get('description', '').strip()
    name = request.form.get('reporter_name', '').strip()
    report_types = {
        'Fire', 'Earthquake Damage', 'Landslide', 'Collapsed Bridge', 'Flood', 'Road Blocked',
        'Structural Damage', 'Stranded Persons', 'Fallen Tree', 'Power Outage', 'Other',
    }
    if report_type not in report_types or not desc or len(desc) > 2000 or len(name) > 100:
        return jsonify({"status": "error", "message": "Choose an incident type and enter a description of up to 2,000 characters. Names are limited to 100 characters."}), 400
    lat = _safe_float(request.form.get('lat'), 0.0)
    lon = _safe_float(request.form.get('lon'), 0.0)
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return jsonify({"status": "error", "message": "Invalid coordinates."}), 400
    ts = datetime.now(timezone.utc).isoformat()

    image_path = ''
    if 'image' in request.files:
        file = request.files['image']
        if file and file.filename:
            import uuid
            ext = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
            if ext not in ALLOWED_REPORT_IMAGE_EXTENSIONS:
                return jsonify({"status": "error", "message": "Unsupported image type. Use JPG, PNG, GIF, or WEBP."}), 400
            filename = f"{uuid.uuid4().hex}.{ext}"
            save_path = os.path.join(UPLOAD_FOLDER, filename)
            file.save(save_path)
            # Verify the uploaded bytes are actually a decodable image (not e.g. an
            # HTML/SVG file with an image extension slapped on it) before it becomes
            # a publicly-servable file under /static/uploads/.
            try:
                from PIL import Image
                with Image.open(save_path) as im:
                    if im.width * im.height > 25_000_000:
                        raise ValueError("Image dimensions exceed the limit")
                    im.verify()
            except Exception:
                try:
                    os.remove(save_path)
                except OSError:
                    pass
                return jsonify({"status": "error", "message": "Invalid or corrupt image file."}), 400
            image_path = f"/static/uploads/{filename}"

    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("INSERT INTO public_reports (report_type, description, lat, lon, reporter_name, timestamp, image_path) VALUES (?, ?, ?, ?, ?, ?, ?)",
                  (report_type, desc, lat, lon, name, ts, image_path))
        report_id = c.lastrowid
        conn.commit()
    finally:
        conn.close()
    
    report_data = {
        "id": report_id,
        "report_type": report_type,
        "description": desc,
        "lat": lat,
        "lon": lon,
        "reporter_name": name,
        "timestamp": ts,
        "image_path": image_path,
        "status": "unverified"
    }
    socketio.emit('new_public_report', report_data, namespace='/dashboard')
    socketio.emit('new_public_report', report_data)
    write_audit("PUBLIC_REPORT", f"type={report_type}, id={report_id}", session_id="public")
    
    return jsonify({"status": "ok", "id": report_id})

@app.route('/api/reports', methods=['GET'])
def get_public_reports():
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("""
            SELECT id, report_type, description, lat, lon, reporter_name, timestamp, status, image_path 
            FROM public_reports 
            WHERE status != 'dismissed' 
            ORDER BY id DESC 
            LIMIT 100
        """)
        rows = c.fetchall()
        reports = []
        for r in rows:
            reports.append({
                "id": r[0],
                "report_type": r[1],
                "description": r[2],
                "lat": r[3],
                "lon": r[4],
                "reporter_name": r[5],
                "timestamp": r[6],
                "status": r[7] or 'unverified',
                "image_path": r[8] or ''
            })
    finally:
        conn.close()
    resp = jsonify({"status": "ok", "data": reports})
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

@app.route('/api/reports/<int:report_id>/verify', methods=['POST'])
@require_login
def verify_public_report(report_id):
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("UPDATE public_reports SET status = 'verified' WHERE id = ?", (report_id,))
        conn.commit()
        c.execute("SELECT id, report_type, description, lat, lon, reporter_name, timestamp, status, image_path FROM public_reports WHERE id = ?", (report_id,))
        row = c.fetchone()
        if not row:
            conn.close()
            return jsonify({"status": "error", "message": "Report not found"}), 404
        report_data = {
            "id": row[0], "report_type": row[1], "description": row[2],
            "lat": row[3], "lon": row[4], "reporter_name": row[5],
            "timestamp": row[6], "status": row[7], "image_path": row[8] or ''
        }
    finally:
        conn.close()
    
    socketio.emit('report_status_updated', {"id": report_id, "status": "verified", "report": report_data}, namespace='/dashboard')
    socketio.emit('report_status_updated', {"id": report_id, "status": "verified", "report": report_data})
    write_audit("REPORT_VERIFIED", f"id={report_id}, type={report_data['report_type']}", session_id="operator")
    
    resp = jsonify({"status": "ok", "report": report_data})
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

@app.route('/api/reports/<int:report_id>/dismiss', methods=['POST'])
@require_login
def dismiss_public_report(report_id):
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("UPDATE public_reports SET status = 'dismissed' WHERE id = ?", (report_id,))
        conn.commit()
    finally:
        conn.close()
    
    socketio.emit('report_status_updated', {"id": report_id, "status": "dismissed"}, namespace='/dashboard')
    socketio.emit('report_status_updated', {"id": report_id, "status": "dismissed"})
    write_audit("REPORT_DISMISSED", f"id={report_id}", session_id="operator")
    
    resp = jsonify({"status": "ok", "id": report_id, "status": "dismissed"})
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

# =========================
# FEATURE 3: HISTORICAL HEATMAP DATA
# =========================
@app.route('/api/heatmap', methods=['GET'])
@require_login
def get_heatmap_data():
    hours = request.args.get('hours', 24, type=int)

    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("SELECT device_id, payload FROM sensor_logs WHERE datetime(timestamp) >= datetime('now', ?)", (f"-{hours} hours",))
        rows = c.fetchall()

        heatmap_data = []
        device_counts = {}
        highest_risk = -1
        highest_risk_device = None
        for device_id, raw_payload in rows:
            try:
                payload = json.loads(raw_payload)
                risk = payload.get("risk_score", 0)
                if risk > 0:
                    lat = payload.get("lat")
                    lon = payload.get("lon")
                    if lat is not None and lon is not None:
                        heatmap_data.append([lat, lon, risk])
                        device_counts[device_id] = device_counts.get(device_id, 0) + 1
                        if risk > highest_risk:
                            highest_risk = risk
                            highest_risk_device = device_id
            except Exception:
                pass
    finally:
        conn.close()

    most_active_zone = max(device_counts, key=device_counts.get) if device_counts else None
    summary = {
        "total": len(heatmap_data),
        "highest_risk_device": highest_risk_device or "N/A",
        "most_active_zone": most_active_zone or "N/A"
    }
    # NOTE: response shape is {points, summary} rather than this API's usual {status, data}
    # wrapper — the frontend's analytics panel (static/app.js generateAnalyticsHeatmap)
    # was already built against exactly this shape; the endpoint just never produced it.
    return jsonify({"status": "ok", "points": heatmap_data, "summary": summary})

# =========================
# FEATURE 5: GEO-FENCE STORAGE
# =========================
@app.route('/api/geofence', methods=['POST'])
@require_login
def create_geofence():
    data = request.json or {}
    name = data.get('name', 'Unnamed')
    coords = data.get('coordinates', [])
    ts = datetime.now(timezone.utc).isoformat()
    
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("INSERT INTO geofences (name, coordinates, created_at, created_by) VALUES (?, ?, ?, ?)",
                  (name, json.dumps(coords), ts, session.get('username', 'operator')))
        gid = c.lastrowid
        conn.commit()
    finally:
        conn.close()
    write_audit("GEOFENCE_CREATED", f"id={gid} name={name}", session_id=session.get('username'))
    return jsonify({"status": "ok", "id": gid})

@app.route('/api/geofences', methods=['GET'])
@require_login
def get_geofences():
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("SELECT id, name, coordinates, created_at, created_by FROM geofences")
        rows = c.fetchall()
        
        data = []
        for r in rows:
            try:
                coords = json.loads(r[2])
            except:
                coords = []
            data.append({
                "id": r[0],
                "name": r[1],
                "coordinates": coords,
                "created_at": r[3],
                "created_by": r[4]
            })
    finally:
        conn.close()
    return jsonify({"status": "ok", "data": data})

@app.route('/api/geofence/<int:id>', methods=['DELETE'])
@require_login
def delete_geofence(id):
    conn = db_connect()
    try:
        c = conn.cursor()
        c.execute("DELETE FROM geofences WHERE id=?", (id,))
        conn.commit()
    finally:
        conn.close()
    write_audit("GEOFENCE_DELETED", f"id={id}", session_id=session.get('username'))
    return jsonify({"status": "ok", "message": "Geofence deleted"})

# =========================
# FEATURE: CLASS SUSPENSION MONITORING (WALANG PASOK)
# =========================
@app.route('/api/class-suspensions', methods=['GET'])
def get_class_suspensions():
    conn = db_connect()
    c = conn.cursor()
    c.execute("SELECT id, level, scope, reason, issued_by, timestamp, active FROM class_suspensions WHERE active = 1 ORDER BY id DESC LIMIT 1")
    row = c.fetchone()
    conn.close()
    
    if row:
        return jsonify({
            "status": "ok",
            "source": "official",
            "data": {
                "id": row[0],
                "level": row[1],
                "scope": row[2],
                "reason": row[3],
                "issued_by": row[4],
                "timestamp": row[5]
            }
        })
        
    # Auto-derive from PAGASA warnings if no manual override
    pagasa = CACHED_WARNINGS.get('pagasa', {})
    auto_level = "Classes Normal"
    auto_reason = "No active automatic suspension guidelines triggered."
    auto_scope = "Taguig City / Metro Manila"
    
    if pagasa.get('features'):
        for f in pagasa['features']:
            level = str(f.get('properties', {}).get('alertlevel', '')).lower()
            if 'red' in level:
                auto_level = "All Levels (Public & Private)"
                auto_reason = "Automatic DepEd / NDRRMC Guidelines (Red Rainfall Warning Active)"
                break
            elif 'orange' in level and auto_level != "All Levels (Public & Private)":
                auto_level = "Pre-School to Senior High School"
                auto_reason = "Automatic DepEd Guidelines (Orange Rainfall Warning Active)"
            elif 'yellow' in level and auto_level == "Classes Normal":
                auto_level = "Pre-School / Kindergarten"
                auto_reason = "Automatic DepEd Guidelines (Yellow Rainfall Warning Active)"

    return jsonify({
        "status": "ok",
        "source": "auto_derived",
        "data": {
            "level": auto_level,
            "scope": auto_scope,
            "reason": auto_reason,
            "issued_by": "VERS Auto-Monitoring System (DepEd EO 77 Rule)",
            "timestamp": datetime.now(timezone.utc).isoformat()
        }
    })

@app.route('/api/class-suspensions', methods=['POST'])
@require_login
def update_class_suspensions():
    data = request.json or {}
    level = data.get('level', 'Classes Normal')
    scope = data.get('scope', 'Taguig City / Metro Manila')
    reason = data.get('reason', 'LGU Announcement / Disaster Protocols')
    ts = datetime.now(timezone.utc).isoformat()
    issued_by = session.get('username', 'operator')
    
    conn = db_connect()
    c = conn.cursor()
    c.execute("UPDATE class_suspensions SET active = 0")
    c.execute("INSERT INTO class_suspensions (level, scope, reason, issued_by, timestamp, active) VALUES (?, ?, ?, ?, ?, 1)",
              (level, scope, reason, issued_by, ts))
    cid = c.lastrowid
    conn.commit()
    conn.close()
    
    suspension_data = {
        "id": cid,
        "level": level,
        "scope": scope,
        "reason": reason,
        "issued_by": issued_by,
        "timestamp": ts,
        "source": "official"
    }
    
    socketio.emit('class_suspension_update', suspension_data, namespace='/dashboard')
    write_audit("CLASS_SUSPENSION_UPDATED", f"level={level} scope={scope}", session_id=issued_by)
    return jsonify({"status": "ok", "data": suspension_data})

def _extract_provs_from_text(match):
    if not match: return {}
    import re
    raw = match.group(1).replace(' and ', ',')
    result = {}
    parts = re.split(r',\s*(?![^()]*\))', raw)
    for part in parts:
        part = part.strip()
        if not part: continue
        m = re.match(r'([^(]+)(?:\((.*?)\))?', part)
        if m:
            prov = m.group(1).strip().lower()
            cities_str = m.group(2)
            cities = [c.strip().lower() for c in cities_str.split(',')] if cities_str else []
            result[prov] = cities
    return result

def normalize_name(s):
    import re
    s = s.lower().replace('ñ', 'n').replace('city', '').replace('kalookan', 'caloocan')
    return re.sub(r'[^a-z0-9]', '', s)

def parse_pagasa_bulletin(text, all_provinces):
    return vers_bulletin.parse(text, all_provinces)


@app.route('/api/warnings/clear', methods=['POST'])
def clear_all_warnings_api():
    global CACHED_WARNINGS, CACHED_WARNINGS_JSON
    CACHED_WARNINGS["pagasa"] = {"type": "FeatureCollection", "features": []}
    CACHED_WARNINGS["gdacs"] = {"type": "FeatureCollection", "features": []}
    CACHED_WARNINGS_JSON = json.dumps({"status": "ok", "data": CACHED_WARNINGS})
    if socketio:
        socketio.emit("warnings_update", CACHED_WARNINGS, namespace="/dashboard")
    return jsonify({"status": "ok", "message": "All warnings cleared successfully"})

@app.route('/api/warnings/bulletin', methods=['POST'])
def post_manual_bulletin():
    """Allows operator or webhook to post a PAGASA Heavy Rainfall Warning bulletin text."""
    global CACHED_WARNINGS, CACHED_WARNINGS_JSON
    data = request.get_json(silent=True) or {}
    text = data.get('text', '')
    if not text:
        return jsonify({"status": "error", "message": "Text is required"}), 400

    all_provinces = vers_bulletin.boundaries()

    active_warnings = parse_pagasa_bulletin(text, all_provinces)
    try:
        vers_warnlog.log_bulletin(text, active_warnings, dict(vers_bulletin.INFO), source="manual:operator")
    except Exception as e:
        print("Warning log (manual) error:", e)
    CACHED_WARNINGS["pagasa"] = {
        "type": "FeatureCollection",
        "features": active_warnings
    }
    CACHED_WARNINGS_JSON = json.dumps({"status": "ok", "data": CACHED_WARNINGS})
    if socketio:
        socketio.emit("warnings_update", CACHED_WARNINGS, namespace="/dashboard")
    return jsonify({"status": "ok", "count": len(active_warnings)})

def _threat_polling_task():
    """Background task to poll GDACS and PAGASA warnings actively."""
    global CACHED_WARNINGS, CACHED_WARNINGS_JSON
    import requests
    from bs4 import BeautifulSoup
    import re
    
    all_provinces = vers_bulletin.boundaries()

    # Clean initial warning state (no stuck simulated warnings)
    CACHED_WARNINGS["pagasa"] = {
        "type": "FeatureCollection",
        "features": []
    }
    CACHED_WARNINGS_JSON = json.dumps({"status": "ok", "data": CACHED_WARNINGS})
        
    while True:
        try:
            # Poll GDACS (storms near the Philippines only; the last good copy stays on failure)
            gdacs_data = vers_gdacs.fetch()
            if gdacs_data is not None:
                CACHED_WARNINGS["gdacs"] = gdacs_data
                PUBLIC_FEED_UPDATES["gdacs"] = time.time()
                try:
                    vers_warnlog.log_gdacs(gdacs_data)
                except Exception as e:
                    print("Warning log (GDACS) error:", e)
        except Exception as e:
            print("GDACS Poll Error:", e)

        try:
            # Live PAGASA scraper from the website
            try:
                headers = {"User-Agent": "Mozilla/5.0"}
                res = requests.get("https://www.pagasa.dost.gov.ph/regional-forecast/ncrprsd", headers=headers, timeout=10)
                res.raise_for_status()
                eventlet.sleep(0)
                soup = BeautifulSoup(res.text, 'html.parser')
                text = soup.get_text(separator=' ')
                
                scraped_warnings = parse_pagasa_bulletin(text, all_provinces)
                try:
                    m = re.search(r"Heavy Rainfall (?:Warning|Advisory)\s+No.*?(?=For more information|$)", text, re.I | re.S)
                    vers_warnlog.log_bulletin(m.group(0)[:20000] if m else None, scraped_warnings, dict(vers_bulletin.INFO),
                                              source="pagasa-ncrprsd", url="https://www.pagasa.dost.gov.ph/regional-forecast/ncrprsd")
                except Exception as e:
                    print("Warning log (PAGASA) error:", e)
                CACHED_WARNINGS["pagasa"] = {
                    "type": "FeatureCollection",
                    "features": scraped_warnings,
                }
                PUBLIC_FEED_UPDATES["pagasa"] = time.time()
            except Exception as e:
                print("PAGASA Web Scrape Error:", e)

            # Pre-serialize the entire response to bypass jsonify latency on HTTP requests
            CACHED_WARNINGS_JSON = json.dumps({"status": "ok", "data": CACHED_WARNINGS})
            
            # Broadcast the updated cached warnings to all connected clients immediately
            if socketio:
                socketio.emit("warnings_update", CACHED_WARNINGS, namespace="/dashboard")
        except Exception as e:
            print("PAGASA Poll Error:", e)
            
        # Poll every 5 minutes
        time.sleep(300)

def parse_fb_suspension_text(text):
    """Analyzes text from official FB post to determine class suspension level and details."""
    text_lower = text.lower()
    keywords = ["suspension", "suspend", "walang pasok", "classes", "klase", "nagdeklara", "deklara"]
    if not any(k in text_lower for k in keywords):
        return None
        
    level = "Classes Normal"
    if "all levels" in text_lower or "lahat ng antas" in text_lower:
        level = "All Levels (Public & Private)"
    elif "senior high" in text_lower or "high school" in text_lower or "sekondarya" in text_lower:
        level = "Pre-School to Senior High School"
    elif "pre-school" in text_lower or "kinder" in text_lower or "elementary" in text_lower:
        level = "Pre-School / Kindergarten"
    elif "resumed" in text_lower or "may pasok" in text_lower or "tuloy ang klase" in text_lower:
        level = "Classes Normal / Resumed"
    else:
        level = "All Levels (Public & Private)"
        
    scope = "Taguig City / Metro Manila" if ("metro manila" in text_lower or "ncr" in text_lower or "taguig" in text_lower) else "Taguig City"
    reason = text[:140].strip() + ("..." if len(text) > 140 else "")
    
    return {
        "level": level,
        "scope": scope,
        "reason": f"FB Announcement (@{FB_PAGE_HANDLE}): {reason}",
        "issued_by": f"Facebook Page (@{FB_PAGE_HANDLE})"
    }

def _facebook_suspension_poller_task():
    """Background task to poll public Facebook page announcements for Class Suspensions."""
    import requests
    from bs4 import BeautifulSoup
    import re
    
    last_processed_text = ""
    
    while True:
        try:
            posts = []
            
            # Method 1: Official Facebook Graph API
            if FB_ACCESS_TOKEN and FB_PAGE_HANDLE:
                try:
                    url = f"https://graph.facebook.com/v18.0/{FB_PAGE_HANDLE}/posts?access_token={FB_ACCESS_TOKEN}&limit=5"
                    r = requests.get(url, timeout=10)
                    if r.status_code == 200:
                        data = r.json()
                        for item in data.get('data', []):
                            if 'message' in item:
                                posts.append(item['message'])
                except Exception as e:
                    print("[FB POLLER] Graph API error:", e)
            
            # Method 2: Public FB Page web scraper fallback
            if not posts and FB_PAGE_HANDLE:
                try:
                    headers = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"}
                    url = f"https://mbasic.facebook.com/{FB_PAGE_HANDLE}"
                    r = requests.get(url, headers=headers, timeout=10)
                    if r.status_code == 200:
                        eventlet.sleep(0)
                        soup = BeautifulSoup(r.text, 'html.parser')
                        articles = soup.find_all(['article', 'div'], id=re.compile(r'u_\d+_\d+'))
                        for art in articles[:5]:
                            txt = art.get_text(separator=' ').strip()
                            if txt:
                                posts.append(txt)
                except Exception as e:
                    print("[FB POLLER] Web scrape error:", e)

            # Analyze posts
            for post_text in posts:
                if post_text == last_processed_text:
                    continue
                    
                parsed = parse_fb_suspension_text(post_text)
                if parsed:
                    last_processed_text = post_text
                    ts = datetime.now(timezone.utc).isoformat()
                    
                    conn = db_connect()
                    c = conn.cursor()
                    c.execute("UPDATE class_suspensions SET active = 0")
                    c.execute("INSERT INTO class_suspensions (level, scope, reason, issued_by, timestamp, active) VALUES (?, ?, ?, ?, ?, 1)",
                              (parsed['level'], parsed['scope'], parsed['reason'], parsed['issued_by'], ts))
                    cid = c.lastrowid
                    conn.commit()
                    conn.close()
                    
                    suspension_data = {
                        "id": cid,
                        "level": parsed['level'],
                        "scope": parsed['scope'],
                        "reason": parsed['reason'],
                        "issued_by": parsed['issued_by'],
                        "timestamp": ts,
                        "source": "official"
                    }
                    
                    socketio.emit('class_suspension_update', suspension_data, namespace='/dashboard')
                    write_audit("FB_CLASS_SUSPENSION_DETECTED", f"level={parsed['level']} page={FB_PAGE_HANDLE}", session_id="fb_poller")
                    print(f"[FB POLLER] Detected class suspension from @{FB_PAGE_HANDLE}: {parsed['level']}")
                    break
        except Exception as e:
            print("[FB POLLER] General Error:", e)
            
        time.sleep(180)

# Start background threads
_report_thread = Thread(target=_daily_report_scheduler, daemon=True)
_report_thread.start()

_polling_thread = Thread(target=_threat_polling_task, daemon=True)
_polling_thread.start()

_fb_thread = Thread(target=_facebook_suspension_poller_task, daemon=True)
_fb_thread.start()


# =========================
# TUNNEL & MOBILE ACCESS (CLOUDFLARE ONLY)
# =========================
def get_active_cloudflare_tunnel_url():
    configured = os.environ.get("VERS_PUBLIC_URL")
    if configured:
        return configured

    # 1. Search /tmp/cloudflared.log for latest trycloudflare.com URL
    if os.path.exists("/tmp/cloudflared.log"):
        try:
            import re
            with open("/tmp/cloudflared.log", "r") as f:
                matches = re.findall(r"https://[a-zA-Z0-9-]+\.trycloudflare\.com", f.read())
                if matches:
                    return matches[-1]
        except Exception:
            pass

    # 2. Search /tmp/tunnel_url.txt
    if os.path.exists("/tmp/tunnel_url.txt"):
        try:
            with open("/tmp/tunnel_url.txt", "r") as f:
                for line in f:
                    line = line.strip()
                    if "trycloudflare.com" in line:
                        return line
        except Exception:
            pass

    return None

@app.route("/api/tunnel-url")
def get_tunnel_url():
    cf_url = get_active_cloudflare_tunnel_url()
    resp = jsonify({
        "tunnel_url": cf_url,
        "local_url": f"http://{request.host}",
        "status": "active" if cf_url else "connecting"
    })
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

@app.route("/api/tunnel-qr.svg")
def get_tunnel_qr():
    cf_url = get_active_cloudflare_tunnel_url()
    # If tunnel is ready, QR ALWAYS encodes the Cloudflare Tunnel URL sent to email
    url = cf_url if cf_url else f"http://{request.host}"
    try:
        import qrcode
        import qrcode.image.svg
        import io
        from flask import Response
        factory = qrcode.image.svg.SvgPathImage
        img = qrcode.make(url, image_factory=factory)
        buf = io.BytesIO()
        img.save(buf)
        resp = Response(buf.getvalue(), mimetype="image/svg+xml")
        resp.headers["Access-Control-Allow-Origin"] = "*"
        return resp
    except Exception as e:
        return f"QR Error: {e}", 500

# =========================
# SEISMIC ACTIVITY (DOST-PHIVOLCS / USGS)
# =========================
@app.route("/api/seismic/history")
def get_seismic_history():
    months = request.args.get("months", 6, type=int)
    min_mag = request.args.get("min_mag", 3.0, type=float)
    limit = request.args.get("limit", 1500, type=int)
    
    cutoff_ms = int((time.time() - (months * 30 * 86400)) * 1000)
    
    conn = db_connect()
    c = conn.cursor()
    # Check if table exists
    c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='seismic_events'")
    if not c.fetchone():
        conn.close()
        return jsonify([])

    rows = c.execute("""
        SELECT id, title, magnitude, depth, lat, lon, place, timestamp, epoch_ms, source, significance
        FROM seismic_events
        WHERE epoch_ms >= ? AND magnitude >= ?
        ORDER BY epoch_ms ASC
        LIMIT ?
    """, (cutoff_ms, min_mag, limit)).fetchall()
    conn.close()
    
    events = []
    for r in rows:
        events.append({
            "id": r[0],
            "title": r[1],
            "magnitude": r[2],
            "depth": r[3],
            "lat": r[4],
            "lon": r[5],
            "place": r[6],
            "timestamp": r[7],
            "epoch_ms": r[8],
            "source": r[9],
            "significance": r[10]
        })
    resp = jsonify(events)
    resp.headers["Access-Control-Allow-Origin"] = "*"
    return resp

@app.route("/api/seismic/sync", methods=["POST"])
def sync_seismic_api():
    try:
        import urllib.request
        from datetime import datetime, timedelta, timezone
        
        end_time = datetime.now(timezone.utc)
        start_time = end_time - timedelta(days=180)
        start_str = start_time.strftime('%Y-%m-%d')
        end_str = end_time.strftime('%Y-%m-%d')
        
        url = (
            "https://earthquake.usgs.gov/fdsnws/event/1/query?format=geojson"
            f"&starttime={start_str}&endtime={end_str}"
            "&minlatitude=4.0&maxlatitude=22.0&minlongitude=114.0&maxlongitude=128.0"
            "&minmagnitude=3.0&orderby=time-asc"
        )
        req = urllib.request.Request(url, headers={'User-Agent': 'VERS-Emergency-Monitor/1.0'})
        with urllib.request.urlopen(req, timeout=20) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            features = data.get('features', [])
            
        conn = db_connect()
        c = conn.cursor()
        c.execute('''
            CREATE TABLE IF NOT EXISTS seismic_events (
                id TEXT PRIMARY KEY, title TEXT, magnitude REAL, depth REAL,
                lat REAL, lon REAL, place TEXT, timestamp TEXT, epoch_ms INTEGER,
                source TEXT DEFAULT 'DOST-PHIVOLCS / USGS Seismic Network',
                significance INTEGER DEFAULT 0, felt_intensity TEXT DEFAULT ''
            )
        ''')
        c.execute('CREATE INDEX IF NOT EXISTS idx_seismic_epoch ON seismic_events(epoch_ms)')
        
        count = 0
        for f in features:
            props = f.get('properties', {})
            geom = f.get('geometry', {})
            coords = geom.get('coordinates', [0, 0, 0])
            eid = f.get('id')
            epoch_ms = props.get('time', 0)
            ts_iso = datetime.fromtimestamp(epoch_ms / 1000.0, timezone.utc).isoformat()
            
            c.execute('''
                INSERT OR REPLACE INTO seismic_events 
                (id, title, magnitude, depth, lat, lon, place, timestamp, epoch_ms, source, significance)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'USGS', ?)
            ''', (eid, props.get('title', ''), props.get('mag', 0.0), coords[2] if len(coords) > 2 else 0.0,
                  coords[1], coords[0], props.get('place', ''), ts_iso, epoch_ms, props.get('sig', 0)))
            count += 1
        conn.commit()
        conn.close()
        return jsonify({"status": "success", "count": count})
    except Exception as e:
        return jsonify({"status": "error", "message": str(e)}), 500

# =========================
# SOCKET.IO EVENTS
# =========================
@socketio.on('connect', namespace='/dashboard')
def handle_connect():
    if not session.get("logged_in"):
        return False
    global TOTAL_CONNECTIONS_EVER
    CONNECTED_CLIENTS.add(request.sid)
    TOTAL_CONNECTIONS_EVER += 1
    socketio.emit('warnings_update', CACHED_WARNINGS, to=request.sid, namespace='/dashboard')
    # Broadcast updated client count to all
    socketio.emit('client_count', {'current': len(CONNECTED_CLIENTS), 'total': TOTAL_CONNECTIONS_EVER}, namespace='/dashboard')
    # Instantly replay latest device telemetry to the newly connected instance
    for did, pl in LATEST_DEVICES.items():
        socketio.emit('sensor_update', {'device_id': did, 'payload': pl}, to=request.sid, namespace='/dashboard')

@socketio.on('disconnect', namespace='/dashboard')
def handle_disconnect():
    CONNECTED_CLIENTS.discard(request.sid)
    socketio.emit('client_count', {'current': len(CONNECTED_CLIENTS), 'total': TOTAL_CONNECTIONS_EVER}, namespace='/dashboard')

# =========================
# STARTUP
# =========================
if __name__ == "__main__":
    preload_latest_devices()
    vers_seismic.start(db_connect)
    stop_event = Event()
    socketio.start_background_task(mqtt_thread, stop_event)
    try:
        print("Starting VERS System (Flask + SocketIO + handbook retrieval)")
        print(f"Server will run on http://{FLASK_HOST}:{FLASK_PORT}")
        socketio.run(app, host=FLASK_HOST, port=FLASK_PORT, debug=False)
    except KeyboardInterrupt:
        print("Shutting down")
    finally:
        stop_event.set()
        mqtt_client.disconnect()
        scheduler.shutdown()
