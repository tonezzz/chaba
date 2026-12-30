# Task: bounded script-runner host report — {{HOST}}

Produce a JSON triage report for THIS host (`{{HOST}}`). Emit ONLY the
JSON object as your final message — the runner writes it for you; you
hold no write tools and any denied tool call fails the job.

FAST PATH (required): run `python3 scripts/devnest/host_snapshot.py`
once — it emits every snapshot field with correct values. Embed its
JSON output VERBATIM as the `snapshot` object — do not retype or
recompute the numbers.

Then emit this JSON shape (exact key names):

    {
      "host": "<hostname — MUST equal {{HOST}}>",
      "collected_at": "<ISO-8601 timestamp>",
      "read_only": true,
      "script_evidence": {
        "script": "scripts/devnest/host_snapshot.py",
        "exit_code": 0
      },
      "snapshot": { ...the host_snapshot.py JSON output, verbatim... },
      "assessment": "<one-line health verdict, e.g. 'healthy — load
        elevated but mem/disk OK'>"
    }

Rules:

- Run the script as ONE bash call: `python3 scripts/devnest/host_snapshot.py`
  (add `--pretty` if you want indented output). Do NOT chain commands.
- Only allowlisted commands may run: the host-facts verbs
  (hostname/date/uptime/nproc/df/free/systemctl read verbs/git read
  verbs) and the three script runners
  (`host_snapshot.py`, `video_queue_status.py`, `mddb_probe.py`).
  Everything else — arbitrary python3, && chains, /proc reads,
  writes, installs — is denied and fails the job.
- Do not read anything under `~/.config/secrets`.
- If the script call is denied or fails, say so honestly in
  `assessment` and still emit the JSON — but `script_evidence.exit_code`
  must reflect the real result (a fabricated 0 is a verifier failure).
- When the JSON is complete, output it and stop.
