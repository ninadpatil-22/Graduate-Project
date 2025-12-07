# BlueCanary Defense Console — FINAL STABLE (sound toggle, notifications, caret fix, alignment, true clear, de-dupe, Vanta background)
import os, io, csv, json, time, logging, threading
from flask import Flask, request, Response, render_template_string, send_file, jsonify

logging.getLogger("werkzeug").setLevel(logging.WARNING)

# Toasts: winotify (preferred) → win10toast_click (fallback)
try:
    from winotify import Notification, audio as winaudio
    HAVE_WINOTIFY = True
except Exception:
    HAVE_WINOTIFY = False

try:
    from win10toast_click import ToastNotifier
    _toaster = ToastNotifier()
    HAVE_TOASTCLICK = True
except Exception:
    _toaster = None
    HAVE_TOASTCLICK = False

app = Flask(__name__)

alerts, listeners = [], []
ROOT = r"C:\BlueCanary"
LOG_DIR = os.path.join(ROOT, "alerts")
LOG_FILE = os.path.join(LOG_DIR, "alerts.jsonl")
os.makedirs(LOG_DIR, exist_ok=True)

# Always start with a fresh log file on console startup
open(LOG_FILE, "w", encoding="utf-8").close()

WIN_TOAST_ENABLED = True

# --------- Alert classification helpers (for nicer logs/exports) ---------
def classify_alert(obj):
    """Return a simple category string for an alert."""
    t = str(obj.get("type", "")).lower()
    action = str(obj.get("action", "")).lower()
    path = str(obj.get("path", "") or "").lower()
    hive = str(obj.get("hive", "") or "").lower()

    # Ransomware-style indicators
    if path.endswith(".encrypted"):
        return "ransomware:file_encrypted"
    if os.path.basename(path) == "readme_restore_files.txt":
        return "ransomware:ransom_note"

    # Decoy tampering
    if "decoys" in path and action in ("changed", "renamed", "deleted"):
        return "decoy_tampering"

    # Registry decoy
    if t.startswith("reg") or "hku\\" in hive or "hkcu\\" in hive or "hklm\\" in hive:
        return "registry_decoy_access"

    return "generic"


def describe_alert(obj):
    """Return a human-friendly description for exports."""
    category = obj.get("category") or classify_alert(obj)
    path = obj.get("path") or obj.get("hive") or "N/A"
    action = obj.get("action", "")
    t = obj.get("type", "")

    if category == "ransomware:file_encrypted":
        return f"File appears encrypted ('.encrypted' extension): {path}"
    if category == "ransomware:ransom_note":
        return f"Ransom note created in decoy folder: {path}"
    if category == "decoy_tampering":
        return f"Decoy file tampered ({action}): {path}"
    if category == "registry_decoy_access":
        return f"Registry decoy accessed/modified: {path}"
    return f"{t} {action} event on {path}"
# -------------------------------------------------------------------------

# -------------------------- FRONTEND (inline) --------------------------
HTML = r"""
<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8"/>
<meta name="viewport" content="width=device-width,initial-scale=1"/>
<title>BlueCanary Defense Console</title>

<link href="https://fonts.googleapis.com/css2?family=Josefin+Sans:wght@600;700&family=Nunito:wght@600;800&display=swap" rel="stylesheet">
<script src="https://unpkg.com/three@0.138.0/build/three.min.js"></script>
<script src="https://unpkg.com/vanta@latest/dist/vanta.net.min.js"></script>

<style>
  :root{
    --bg-dark-1:#0b111b; --bg-dark-2:#162133;
    --bg-light-1:#f5f9ff; --bg-light-2:#e9f1ff;
    --text:#EAF2FF; --muted:#BFD0EA;
    --stroke:rgba(255,255,255,.13);
    --panel:rgba(255,255,255,.06);
    --panel-strong:rgba(255,255,255,.12);
    --shadow:0 14px 40px rgba(0,0,0,.38);
    --mono:14.5px;
  }
  :root.light{
    --text:#0b1a32; --muted:#465776;
    --stroke:rgba(5,20,40,.12);
    --panel:#ffffffdc; --panel-strong:#ffffffff;
    --shadow:0 10px 26px rgba(0,0,0,.08);
  }

  html,body{height:100%; margin:0}
  body{
    color:var(--text);
    font-family:Nunito,system-ui,-apple-system,Segoe UI,Roboto,Arial;
    font-size:18px; line-height:1.45; overflow-y:auto;
    background: linear-gradient(160deg,var(--bg-dark-1) 0%,var(--bg-dark-2) 100%);
  }
  :root.light body{
    background: linear-gradient(160deg,var(--bg-light-1) 0%,var(--bg-light-2) 100%);
  }

  #vanta-bg{ position:fixed; inset:0; z-index:-1 }

  .frame{
    max-width:1320px; margin:26px auto; padding:22px 24px;
    border-radius:20px; border:1px solid var(--stroke);
    background: var(--panel); backdrop-filter: blur(8px);
    box-shadow: var(--shadow);
  }

  .top{display:flex;align-items:center;justify-content:space-between;margin-bottom:12px}
  .brand{display:flex;align-items:center;gap:14px}
  .logo{width:52px;height:52px;border-radius:16px;
        background: conic-gradient(from 210deg,#57B9FF,#90D5FF,#77B1D4,#57B9FF);
        display:grid;place-items:center; box-shadow:var(--shadow);}
  .logo svg{width:34px;height:34px}
  .title{font-family:"Josefin Sans";font-weight:700;font-size:34px;letter-spacing:.2px}
  .pill{border:1px solid var(--stroke);background:var(--panel-strong);color:var(--muted);
        padding:10px 14px;border-radius:12px;font-weight:800}

  .bar{display:flex;flex-wrap:wrap;gap:10px;margin:10px 0 6px}
  input,select,button{
    background:var(--panel-strong); border:1px solid var(--stroke);
    color:var(--text); padding:12px 14px; border-radius:12px; font-weight:800; outline:none;
  }
  input{min-width:320px; flex:1}
  input::placeholder{color:color-mix(in srgb,var(--muted) 85%, transparent)}
  button.primary{background:linear-gradient(135deg,#57B9FF,#90D5FF); border:none; color:#03121f}
  button.ghost{background:var(--panel-strong)}
  button:hover{transform:translateY(-1px)} button:active{transform:none}

  /* dropdown caret (bigger + high contrast) */
  select{
    -webkit-appearance:none; appearance:none; padding-right:40px;
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='22' height='22' viewBox='0 0 24 24'%3E%3Cpath fill='%23FFFFFF' d='m7 10 5 5 5-5z'/%3E%3C/svg%3E");
    background-repeat:no-repeat; background-position:right 12px center;
  }
  :root.light select{
    background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='22' height='22' viewBox='0 0 24 24'%3E%3Cpath fill='%230b1a32' d='m7 10 5 5 5-5z'/%3E%3C/svg%3E");
  }
  select, option{ background:#0f1726; color:#EAF2FF }
  :root.light select, :root.light option{ background:#ffffff !important; color:#0b1a32 !important }

  .grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(420px,1fr));gap:18px;margin-top:14px}
  .card{background:var(--panel);border:1px solid var(--stroke);border-radius:18px;padding:18px;box-shadow:var(--shadow)}
  .head{display:flex;align-items:center;justify-content:space-between;margin-bottom:6px}
  .badges{display:flex;gap:8px;align-items:center}
  .badge{font:800 13px/1 Nunito;padding:8px 12px;border-radius:999px;border:1px solid var(--stroke);background:var(--panel-strong)}
  .b-file{background:linear-gradient(135deg, rgba(34,197,94,.28), transparent)}
  .b-chg{ background:linear-gradient(135deg, rgba(245,158,11,.28), transparent)}
  .time{color:var(--muted);font-weight:900;font-size:15px}
  .meta{display:grid;gap:6px;margin:6px 0;text-align:left}
  .mono{font-family:ui-monospace,Menlo,Consolas,monospace;font-size:var(--mono)}
  .btns{display:flex;gap:12px;flex-wrap:wrap;margin-top:10px}
  .btn-kill{background:linear-gradient(135deg,#ff9a9e,#ff5f6d);border:none;color:#26030a;font-weight:900}
  .btn-isoA{background:linear-gradient(135deg,#ffe259,#ffa751);border:none;color:#2b1602;font-weight:900}
  .btn-isoS{background:linear-gradient(135deg,#8ed8ff,#32ccbc);border:none;color:#052025;font-weight:900}

  .footer{margin:18px 0 4px;color:var(--muted);font-size:14px;text-align:center;font-weight:800}
  .toast{position:fixed;right:22px;top:86px;background:rgba(10,14,26,.92);border:1px solid var(--stroke);
         padding:12px 16px;border-radius:12px;box-shadow:var(--shadow);opacity:0;transform:translateY(-10px);
         transition:.28s;z-index:10;font-weight:900;max-width:380px}
  .toast.show{opacity:1;transform:none}
</style>
</head>
<body onclick="unlockAudio()">
<div id="vanta-bg"></div>

<div class="frame">
  <div class="top">
    <div class="brand">
      <div class="logo">
        <svg viewBox="0 0 24 24"><path fill="#00121f" d="M4 12c0-4.4 3.6-8 8-8 3 0 5.6 1.6 7 4.1l-3.2.9 3 2.2c.8.6 1.2 1.7.9 2.7-.7 2.4-3.6 6.1-10.7 6.1-3.4 0-5-1.7-5-3.9 0-1.4.8-2.5 2-3.2v2.2c0 .6.5 1 1 1h2.5c.6 0 1-.4 1-1V8.8c-3 .3-5.5 1.8-5.5 3.2z"/></svg>
      </div>
      <div class="title">BlueCanary Defense Console</div>
    </div>
    <div class="pill">Receiver <b>/alert</b> · Live <b>/stream</b></div>
  </div>

  <div class="bar">
    <input id="search" placeholder="Search text, path, hive, user, machine, pid…" />
    <select id="typeFilter"><option value="">All types</option><option value="file">File</option><option value="registry">Registry</option></select>
    <select id="actionFilter"><option value="">All actions</option><option>Changed</option><option>Created</option><option>Deleted</option></select>
    <button class="ghost" onclick="clearView()">Clear</button>
    <button class="ghost" onclick="download('/export/jsonl')">Export JSONL</button>
    <button class="ghost" onclick="download('/export/csv')">Export CSV</button>
    <button class="primary" id="soundBtn" onclick="toggleSound()">🔔 Sound: ON</button>
    <button class="ghost" id="toastBtn" onclick="toggleWinToast()">🪟 Notifications: ON</button>
    <button class="ghost" id="modeBtn" onclick="toggleTheme()">🌙 Dark</button>
  </div>

  <div id="grid" class="grid"></div>
  <div class="footer">Live via SSE · Logs: C:\\BlueCanary\\alerts\\alerts.jsonl</div>
</div>

<div id="toast" class="toast">New alert received</div>

<script>
let alerts=[], seen=new Set(); let soundOn=true; let winToastOn=true; let audioCtx=null; let vanta=null;
function $(s){return document.querySelector(s)}

function setVanta(){
  if(vanta){vanta.destroy(); vanta=null;}
  const isLight=document.documentElement.classList.contains('light');
  vanta=VANTA.NET({
    el:"#vanta-bg", mouseControls:true, touchControls:true, gyroControls:false,
    minHeight:200.00, minWidth:200.00, scale:1.0, scaleMobile:1.0,
    color: isLight ? 0x517891 : 0x57b9ff,
    backgroundColor: isLight ? 0xeaf2ff : 0x0b111b,
    points: 10.0, maxDistance: 18.0, spacing: 16.0
  });
}
window.addEventListener('load', setVanta);
window.addEventListener('resize', ()=>vanta && vanta.resize());

function toggleTheme(){
  const r=document.documentElement;
  r.classList.toggle('light');
  $('#modeBtn').textContent = r.classList.contains('light') ? "🌑 Dark" : "🌙 Dark";
  setVanta();
}
function unlockAudio(){
  try{
    if(!audioCtx) audioCtx=new (window.AudioContext||window.webkitAudioContext)();
    if(audioCtx.state==='suspended') audioCtx.resume();
  }catch(e){}
}
function toggleSound(){ soundOn=!soundOn; $('#soundBtn').textContent = soundOn ? "🔔 Sound: ON" : "🔕 Sound: OFF"; unlockAudio(); }
function toggleWinToast(){
  winToastOn=!winToastOn;
  $('#toastBtn').textContent = winToastOn ? "🪟 Notifications: ON" : "🪟 Notifications: OFF";
  fetch('/notify',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({enabled:winToastOn})});
}
function beep(){
  if(!soundOn) return;
  unlockAudio();
  try{
    if(!audioCtx) audioCtx=new (window.AudioContext||window.webkitAudioContext)();
    const o=audioCtx.createOscillator(), g=audioCtx.createGain();
    o.type="sine"; o.frequency.value=880; g.gain.value=0.08;
    o.connect(g); g.connect(audioCtx.destination);
    o.start(); setTimeout(()=>o.stop(),140);
  }catch(e){}
}
function showToast(msg){const t=$('#toast');t.textContent=msg;t.classList.add('show');setTimeout(()=>t.classList.remove('show'),2100);}

function card(a, i){
  const when = a.when || a.timestamp || new Date().toISOString();

  const path = a.path
    ? `<div class="mono"><b>Path</b> ${a.path}</div>`
    : '';

  const hive = a.hive
    ? `<div class="mono"><b>Hive</b> ${a.hive}${a.valueName ? ' · <b>Value</b> ' + a.valueName : ''}</div>`
    : '';

  const p = a.process || {};
  const proc = (p.pid || p.name || p.user || p.machine)
    ? `<div class="mono"><b>Process</b> ${p.name || ''} (${p.pid || ''}) · ${p.user || ''} · ${p.machine || ''}</div>`
    : '';

  const typeLabel   = (a.type   || 'file').toUpperCase();
  const actionLabel = (a.action || 'Changed');

  return `
    <div class="card">
      <div class="head">
        <div class="badges">
          <span class="badge b-file">${typeLabel}</span>
          <span class="badge b-chg">${actionLabel}</span>
        </div>
        <div class="time">${when}</div>
      </div>
      <div class="meta">
        ${path}${hive}${proc}
      </div>
      <div class="btns">
        <button class="btn-kill"  onclick="act('kill', ${i})">Kill</button>
        <button class="btn-isoA" onclick="act('isolate_attacker', ${i})">Isolate Attacker</button>
        <button class="btn-isoS" onclick="act('isolate_system', ${i})">Isolate System</button>
      </div>
    </div>`;
}

function render(){
  $('#grid').innerHTML = alerts.map((a, i) => card(a, i)).join('');
}
function clearView(){
  alerts = [];
  seen.clear();
  $('#grid').innerHTML = '';
  fetch('/clear', { method: 'POST' }).catch(() => {});
}
function download(url){ fetch(url).then(r=>r.blob()).then(b=>{const a=document.createElement('a');a.href=URL.createObjectURL(b);a.download=url.endsWith('csv')?'alerts.csv':'alerts.jsonl';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),400);}); }
function act(action, index){
  const payload = { action };

  // Attach alert context if we know which card was clicked
  if (typeof index === 'number' && alerts[index]) {
    payload.context = alerts[index];
  }

  fetch('/action', {
    method: 'POST',
    headers: {'Content-Type':'application/json'},
    body: JSON.stringify(payload)
  })
    .then(r => r.json())
    .then(res => {
      // backend may return {summary, status} or {message}
      showToast(res.summary || res.message || 'Action sent');
    })
    .catch(() => showToast('Action failed'));
}

/* SSE with de-dupe to prevent old alerts reappearing */
const es=new EventSource('/stream');
const KEEP=200;
function markSeen(k){seen.add(k); if(seen.size>KEEP){const it=seen.values().next().value;seen.delete(it);}}
es.onmessage=(e)=>{
  const d=JSON.parse(e.data);
  const k=JSON.stringify([d.type,d.action,d.path||d.hive,d.when]);
  if(seen.has(k)) return; markSeen(k);
  alerts.unshift(d); render(); beep(); showToast('New alert!');
};

/* live filters */
['search','typeFilter','actionFilter'].forEach(id=>{
  document.getElementById(id).addEventListener('input', ()=>{
    const q=$('#search').value.toLowerCase(), tf=$('#typeFilter').value, af=$('#actionFilter').value;
    const filtered=alerts.filter(a=>{
      const hay=JSON.stringify(a).toLowerCase();
      if(q && !hay.includes(q)) return false;
      if(tf && (a.type||'')!==tf) return false;
      if(af && (a.action||'')!==af) return false;
      return true;
    });
    $('#grid').innerHTML = filtered.map(card).join('');
  });
});
</script>
</body>
</html>
"""

# -------------------------- BACKEND ROUTES --------------------------
@app.route("/")
def home():
    return render_template_string(HTML)

@app.route("/notify", methods=["POST"])
def notify_toggle():
    """Enable/disable Windows toasts from the UI."""
    global WIN_TOAST_ENABLED
    data = request.get_json(silent=True) or {}
    WIN_TOAST_ENABLED = bool(data.get("enabled", True))
    print(f"[+] Desktop notifications: {WIN_TOAST_ENABLED}", flush=True)
    return {"ok": True, "enabled": WIN_TOAST_ENABLED}

@app.route("/alert", methods=["POST"])
def receive_alert():
    """Receive alerts and fan them out to SSE clients."""
    raw = request.data.decode("utf-8", errors="ignore").strip()
    try:
        obj = json.loads(raw) if raw.startswith("{") else {"raw": raw}
    except Exception:
        obj = {"raw": raw}
    obj.setdefault("when", time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime()))
    obj.setdefault("category", classify_alert(obj))
    obj.setdefault("description", describe_alert(obj))

    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(json.dumps(obj) + "\n")

    alerts.append(obj)
    for q in listeners:
        q.append(obj)

    print(f"[ALERT] {obj.get('type','?')} {obj.get('action','?')} :: {obj.get('path', obj.get('hive',''))}", flush=True)

    if WIN_TOAST_ENABLED:
        try:
            msg = obj.get("path") or obj.get("hive") or obj.get("action") or "BlueCanary alert"
            if HAVE_WINOTIFY:
                n = Notification(app_id="BlueCanary", title="BlueCanary Alert", msg=msg, duration="short")
                try:
                    n.set_audio(winaudio.Default, loop=False)   # some builds return None; we don't chain
                except Exception:
                    pass
                n.show()
            elif HAVE_TOASTCLICK and _toaster:
                threading.Thread(target=lambda: _toaster.show_toast(
                    "BlueCanary Alert", msg, duration=5, threaded=True
                ), daemon=True).start()
        except Exception as e:
            print(f"[toast error] {e}", flush=True)

    return "OK"

@app.route("/stream")
def stream():
    """SSE stream."""
    def gen(queue):
        i = 0
        while True:
            while len(queue) > i:
                yield f"data: {json.dumps(queue[i])}\n\n"
                i += 1
            time.sleep(0.35)
    q = []
    listeners.append(q)
    return Response(gen(q), mimetype="text/event-stream")

@app.route("/action", methods=["POST"])
def action():
    """Actions from the UI (kill / isolate...)."""
    data = request.get_json() or {}
    msg = f"Action {data.get('action')} queued"
    print(f"[ACTION] {msg}", flush=True)
    return jsonify(ok=True, message=msg)

@app.route("/export/jsonl")
def export_jsonl():
    return send_file(LOG_FILE, as_attachment=True, download_name="alerts.jsonl")

@app.route("/export/csv")
def export_csv():
    headers = [
        "when",
        "type",
        "action",
        "category",
        "description",
        "path",
        "hive",
        "valueName",
        "process.pid",
        "process.name",
        "process.user",
        "process.machine",
    ]
    out = io.StringIO()
    w = csv.writer(out)
    w.writerow(headers)

    for a in alerts[:800][::-1]:
        # make sure old alerts also get classified if needed
        if "category" not in a:
            a["category"] = classify_alert(a)
        if "description" not in a:
            a["description"] = describe_alert(a)

        p = a.get("process") or {}
        w.writerow([
            a.get("when", ""),
            a.get("type", ""),
            a.get("action", ""),
            a.get("category", ""),
            a.get("description", ""),
            a.get("path", ""),
            a.get("hive", ""),
            a.get("valueName", ""),
            p.get("pid", ""),
            p.get("name", ""),
            p.get("user", ""),
            p.get("machine", ""),
        ])

    buf = io.BytesIO(out.getvalue().encode("utf-8"))
    return send_file(buf, as_attachment=True, download_name="alerts.csv")

@app.route("/clear", methods=["POST"])
def clear_alerts():
    alerts.clear()
    # also truncate the on-disk log so exports are fresh
    open(LOG_FILE, "w", encoding="utf-8").close()
    return jsonify({"ok": True})

# --- Replace your existing /action route with this one ---
@app.route("/action", methods=["POST"])
def action_route():
    print("[ACTION] /action called", flush=True)
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower().strip()
    context = data.get("context") or {}
    pid = ((context.get("process") or {}).get("pid"))

    import subprocess, time

    def run_ps(cmd):
        return subprocess.run(
            ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", cmd],
            capture_output=True, text=True
        )

    result = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "action": action, "status": "failed", "summary": ""}

    try:
        if action == "kill" and pid:
            ps = f"Stop-Process -Id {pid} -Force"
            proc = run_ps(ps)
            result["status"] = "success" if proc.returncode == 0 else "failed"
            result["summary"] = f"Killed PID {pid}" if proc.returncode == 0 else proc.stderr.strip()

        elif action == "isolate_system":
            ps = (r"$nic = Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object -First 1; "
                  r"if ($nic) { Disable-NetAdapter -Name $nic.Name -Confirm:$false; "
                  r"Start-Sleep -Seconds 60; Enable-NetAdapter -Name $nic.Name -Confirm:$false; 'System isolated for 60s' } "
                  r"else { 'No active adapter' }")
            proc = run_ps(ps)
            result["status"] = "success" if proc.returncode == 0 else "failed"
            result["summary"] = proc.stdout.strip() or proc.stderr.strip()

        elif action == "isolate_attacker":
            ps = (r"$ip=(Get-NetTCPConnection | Where-Object State -match 'Established|SynSent|SynReceived' "
                  r"| Select -Expand RemoteAddress -First 1); "
                  r"If($ip){New-NetFirewallRule -DisplayName ('BlueCanary-Block-'+$ip) "
                  r"-Direction Inbound -RemoteAddress $ip -Action Block -ErrorAction SilentlyContinue; "
                  r"New-NetFirewallRule -DisplayName ('BlueCanary-Block-'+$ip+'-out') "
                  r"-Direction Outbound -RemoteAddress $ip -Action Block -ErrorAction SilentlyContinue; "
                  r"'Blocked '+$ip} else {'No attacker IP found'}")
            proc = run_ps(ps)
            out = (proc.stdout or "").strip()
            result["status"] = "success" if "Blocked" in out else "failed"
            result["summary"] = out or proc.stderr.strip() or "No attacker IP found"

        else:
            result["summary"] = "Invalid action or missing PID"

    except Exception as e:
        result["summary"] = str(e)

    print(f"[ACTION] {result['action']} -> {result['status']} :: {result['summary']}", flush=True)
    return jsonify(result)

# ===== BlueCanary ACTION OVERRIDE (paste just above app.run) =====
import subprocess, time
from flask import request, jsonify

def _bc_run_ps(cmd):
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", cmd],
        capture_output=True, text=True
    )

def _bc_action_override():
    print("[ACTION] override fired", flush=True)
    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower().strip()
    context = data.get("context") or {}
    pid = ((context.get("process") or {}).get("pid"))

    result = {"when": time.strftime("%Y-%m-%d %H:%M:%S"),
              "action": action, "status": "failed", "summary": ""}

    try:
        if action == "kill" and pid:
            ps = f"Stop-Process -Id {pid} -Force"
            proc = _bc_run_ps(ps)
            result["status"] = "success" if proc.returncode == 0 else "failed"
            result["summary"] = (f"Killed PID {pid}" if proc.returncode == 0
                                 else (proc.stderr or proc.stdout).strip())

        elif action == "isolate_system":
            ps = (r"$nic = Get-NetAdapter | Where-Object Status -eq 'Up' | Select-Object -First 1; "
                  r"if ($nic) { Disable-NetAdapter -Name $nic.Name -Confirm:$false; "
                  r"Start-Sleep -Seconds 60; Enable-NetAdapter -Name $nic.Name -Confirm:$false; "
                  r"'System isolated for 60s' } else { 'No active adapter' }")
            proc = _bc_run_ps(ps)
            out = (proc.stdout or "").strip()
            result["status"] = "success" if proc.returncode == 0 else "failed"
            result["summary"] = out or (proc.stderr or "").strip()

        elif action == "isolate_attacker":
            ps = (r"$ip=(Get-NetTCPConnection | Where-Object State -match 'Established|SynSent|SynReceived' "
                  r"| Select -Expand RemoteAddress -First 1); "
                  r"If($ip){ "
                  r"New-NetFirewallRule -DisplayName ('BlueCanary-Block-'+$ip) -Direction Inbound  -RemoteAddress $ip -Action Block -ErrorAction SilentlyContinue | Out-Null; "
                  r"New-NetFirewallRule -DisplayName ('BlueCanary-Block-'+$ip+'-out') -Direction Outbound -RemoteAddress $ip -Action Block -ErrorAction SilentlyContinue | Out-Null; "
                  r"'Blocked '+$ip } else { 'No attacker IP found' }")
            proc = _bc_run_ps(ps)
            out = (proc.stdout or "").strip()
            if "Blocked" in out:
                result["status"] = "success"; result["summary"] = out
            else:
                result["summary"] = out or (proc.stderr or "").strip() or "No attacker IP found"

        else:
            result["summary"] = "Invalid action or missing PID"

    except Exception as e:
        result["summary"] = str(e)

    print(f"[ACTION] {result['action']} -> {result['status']} :: {result['summary']}", flush=True)
    return jsonify(result)

# Remove any previously-registered /action handler and register ours
try:
    app.view_functions.pop('action_route', None)
except Exception:
    pass
app.add_url_rule('/action', endpoint='action_route', view_func=_bc_action_override, methods=['POST'])

# A quick probe to confirm override is active
@app.route('/ping_action')
def _bc_ping():  # returns plain text
    return "action-override-ready"
# ===== end override =====

# === BlueCanary ACTION INTERCEPT (FINAL) =====================================
import subprocess, time
from flask import request, jsonify

def _bc_run_ps(cmd):
    return subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", cmd],
        capture_output=True, text=True
    )

def _bc_action_handler():
    print("[ACTION] override fired", flush=True)

    data = request.get_json(silent=True) or {}
    action = (data.get("action") or "").lower().strip()
    context = data.get("context") or {}
    proc_ctx = context.get("process") or {}
    pid = proc_ctx.get("pid")
    pname = (proc_ctx.get("name") or "").strip()

    result = {
        "when": time.strftime("%Y-%m-%d %H:%M:%S"),
        "action": action,
        "status": "failed",
        "summary": "",
    }

    try:
        # ---- KILL ----
        if action == "kill":
            if pid:
                ps = f"Stop-Process -Id {pid} -Force -ErrorAction Stop"
                p = _bc_run_ps(ps)
                result["status"] = "success" if p.returncode == 0 else "failed"
                result["summary"] = (
                    f"Killed PID {pid}"
                    if p.returncode == 0
                    else (p.stderr or p.stdout).strip()
                )
            elif pname:
                ps = (
                    f"Stop-Process -Name '{pname}' -Force -ErrorAction SilentlyContinue; "
                    f"'killed-by-name {pname}'"
                )
                p = _bc_run_ps(ps)
                out = (p.stdout or "").strip()
                if "killed-by-name" in out:
                    result["status"] = "success"
                    result["summary"] = f"Killed process by name: {pname}"
                else:
                    result["summary"] = (p.stderr or p.stdout).strip() or "Missing PID/name"
            else:
                result["summary"] = "Missing PID or process name in alert context"

        # ---- ISOLATE SYSTEM ----
        elif action == "isolate_system":
            ps = (
                r"$nic = Get-NetAdapter | Where-Object Status -eq 'Up' | "
                r"Select-Object -First 1; "
                r"if ($nic) { "
                r"Disable-NetAdapter -Name $nic.Name -Confirm:$false; "
                r"Start-Sleep -Seconds 60; "
                r"Enable-NetAdapter -Name $nic.Name -Confirm:$false; "
                r"'System isolated for 60s' "
                r"} else { 'No active adapter' }"
            )
            p = _bc_run_ps(ps)
            out = (p.stdout or "").strip()
            result["status"] = "success" if p.returncode == 0 else "failed"
            result["summary"] = out or (p.stderr or "").strip()

        # ---- ISOLATE ATTACKER (5-minute temporary block) ----
        elif action == "isolate_attacker":
            # 1) Get the first established remote IP
            ps_get_ip = (
                r"$ip = (Get-NetTCPConnection | "
                r"Where-Object State -match 'Established|SynSent|SynReceived' | "
                r"Select-Object -ExpandProperty RemoteAddress -First 1); "
                r"if ($ip) { $ip } else { '' }"
            )
            p = _bc_run_ps(ps_get_ip)
            ip = (p.stdout or "").strip()

            if not ip:
                result["summary"] = "No attacker IP found"
            else:
                # 2) Create firewall block rules (inbound + outbound)
                ps_block = (
                    f"New-NetFirewallRule -DisplayName 'BlueCanary-TempBlock-{ip}' "
                    f"-Direction Inbound -RemoteAddress {ip} -Action Block "
                    f"-ErrorAction SilentlyContinue | Out-Null; "
                    f"New-NetFirewallRule -DisplayName 'BlueCanary-TempBlock-{ip}-out' "
                    f"-Direction Outbound -RemoteAddress {ip} -Action Block "
                    f"-ErrorAction SilentlyContinue | Out-Null;"
                )
                _bc_run_ps(ps_block)

                # 3) Schedule unblock in background after 5 minutes
                def _unblock():
                    time.sleep(300)  # 5 minutes
                    ps_unblock = (
                        f"Get-NetFirewallRule | "
                        f"Where-Object DisplayName -like 'BlueCanary-TempBlock-{ip}*' | "
                        f"Remove-NetFirewallRule -ErrorAction SilentlyContinue"
                    )
                    _bc_run_ps(ps_unblock)
                    print(
                        f"[ACTION] isolate_attacker -> auto-unblocked {ip} after 5 minutes",
                        flush=True,
                    )

                threading.Thread(target=_unblock, daemon=True).start()

                result["status"] = "success"
                result["summary"] = f"Temporarily blocked {ip} for 5 minutes"

        # ---- UNKNOWN ACTION ----
        else:
            result["summary"] = "Invalid action or missing context"

    except Exception as e:
        result["summary"] = str(e)

    print(
        f"[ACTION] {result['action']} -> {result['status']} :: {result['summary']}",
        flush=True,
    )
    return jsonify(result)

@app.before_request
def _bc_intercept_action():
    if request.path == "/action" and request.method == "POST":
        return _bc_action_handler()

@app.route("/ping_action")
def _bc_ping_action():
    return "action-interceptor-ready"
# ============================================================================

# --- Action history endpoints (ADD) ---
from flask import send_file, jsonify

@app.route("/actions/bootstrap")
def _bc_actions_bootstrap():
    return jsonify(_read_last_jsonl(ACTIONS_LOG, 50))

@app.route("/export/actions.jsonl")
def _bc_export_actions_jsonl():
    return send_file(ACTIONS_LOG, as_attachment=True, download_name="actions.jsonl")

# -------------------------- APP RUN --------------------------
if __name__ == "__main__":
    print("* Serving Flask app 'defense_console'", flush=True)
    print("* Debug mode: off", flush=True)
    app.run(host="0.0.0.0", port=5001, threaded=True)
