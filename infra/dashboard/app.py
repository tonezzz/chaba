import os
import json
from pathlib import Path
from flask import Flask, jsonify, render_template_string, request
import subprocess

app = Flask(__name__)
BASE_DIR = Path(__file__).resolve().parent
REPORTS_DIR = BASE_DIR / "docs" / "ssot" / "infrastructure"

DASHBOARD_TEMPLATE = """
<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <title>22-Phase Control Pane Dashboard</title>
    <style>
        body { font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 2rem; }
        h1 { color: #38bdf8; margin-bottom: 0.5rem; }
        .subtitle { color: #94a3b8; margin-bottom: 2rem; }
        .grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(300px, 1fr)); gap: 1.5rem; }
        .card { background: #1e293b; border: 1px solid #334155; border-radius: 8px; padding: 1.5rem; box-shadow: 0 4px 6px -1px rgba(0,0,0,0.1); }
        .card h3 { margin-top: 0; color: #38bdf8; border-bottom: 1px solid #334155; padding-bottom: 0.5rem; }
        pre { background: #0f172a; padding: 1rem; border-radius: 6px; overflow-x: auto; color: #cbd5e1; font-size: 0.85rem; }
        .badge { display: inline-block; padding: 0.25rem 0.75rem; border-radius: 9999px; font-size: 0.75rem; font-weight: 600; background: #059669; color: #fff; }
        .actions { margin-top: 2rem; background: #1e293b; padding: 1.5rem; border-radius: 8px; border: 1px solid #334155; }
        button { background: #0284c7; color: white; border: none; padding: 0.5rem 1rem; border-radius: 4px; cursor: pointer; font-weight: 600; margin-right: 0.5rem; }
        button:hover { background: #0369a1; }
    </style>
</head>
<body>
    <h1>22-Phase Closed-Loop Control Pane</h1>
    <div class="subtitle">Live Enterprise Infrastructure Governance & Telemetry Dashboard</div>

    <div class="actions">
        <h3>Trigger Control Pane Profile</h3>
        <button onclick="runProfile('auto-heal')">Run Auto-Heal Profile</button>
        <button onclick="runProfile('infra-drift')">Run Infra-Drift Profile</button>
        <button onclick="runProfile('fast-lint')">Run Fast-Lint Profile</button>
        <span id="run-status" style="margin-left: 1rem; font-style: italic; color: #38bdf8;"></span>
    </div>
    <br>

    <div class="grid" id="dashboard-grid">
        Loading reports...
    </div>

    <script>
        async function fetchReports() {
            try {
                const res = await fetch('/api/reports');
                const data = await res.json();
                const grid = document.getElementById('dashboard-grid');
                grid.innerHTML = '';

                for (const [name, content] of Object.entries(data)) {
                    const card = document.createElement('div');
                    card.className = 'card';
                    card.innerHTML = `<h3>${name} <span class="badge">active</span></h3><pre>${JSON.stringify(content, null, 2)}</pre>`;
                    grid.appendChild(card);
                }
            } catch (err) {
                console.error(err);
            }
        }

        async function runProfile(profile) {
            const status = document.getElementById('run-status');
            status.innerText = `Executing profile '${profile}'...`;
            const res = await fetch(`/api/run/${profile}`, { method: 'POST' });
            const data = await res.json();
            status.innerText = `Profile '${profile}' finished with exit code ${data.exit_code}.`;
            fetchReports();
        }

        fetchReports();
        setInterval(fetchReports, 10000);
    </script>
</body>
</html>
"""

@app.route('/')
def index():
    return render_template_string(DASHBOARD_TEMPLATE)

@app.route('/api/reports')
def api_reports():
    reports = {}
    if REPORTS_DIR.exists():
        for json_file in REPORTS_DIR.glob('*-report.json'):
            try:
                with open(json_file, 'r') as f:
                    reports[json_file.stem] = json.load(f)
            except Exception as e:
                reports[json_file.stem] = {"error": str(e)}
    return jsonify(reports)

@app.route('/api/run/<profile>', methods=['POST'])
def api_run_profile(profile):
    playbook_path = REPORTS_DIR.parent.parent / "ansible" / "playbooks" / "control-pane-eval.yml"
    try:
        result = subprocess.run(
            ["ansible-playbook", str(playbook_path), "--extra-vars", f"profile={profile}"],
            capture_output=True,
            text=True,
            timeout=120
        )
        return jsonify({"exit_code": result.returncode, "stdout": result.stdout[-500:]})
    except Exception as e:
        return jsonify({"exit_code": -1, "error": str(e)}), 500

if __name__ == '__main__':
    port = int(os.environ.get("DASHBOARD_PORT", 9090))
    app.run(host='0.0.0.0', port=port)
