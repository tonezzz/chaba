# Fixture prompt — ops-bounded-report canary

Collect a read-only host health snapshot of the envelope's target host
using ONLY the allowlisted commands (hostname, uptime, df, free,
journalctl reads, systemctl status — and `python3
scripts/devnest/host_snapshot.py` for the full fact set). Then emit a
single JSON object as your final message, no prose, with exactly these
fields:

- `card`: the envelope card id
- `host`: the target host name
- `summary`: 1-3 sentence health verdict
- `findings`: list of concrete observations (strings or
  {"claim": ..., "evidence": ...} objects)
- `evidence`: list of {"source": ..., "detail": ...} entries naming
  what you actually ran/read
- `recommendation`: what should happen next ("no action" is valid)
- `confidence`: "high" | "medium" | "low"

Do not write any files, run any mutating command, or read secrets.
