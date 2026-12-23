# Dispatch outcome — omen-ollama-embed-codify

Card: `omen-ollama-embed-codify` (MEM-1886) — codify omen's hand-managed
ollama embed tuning via ansible.

## What changed (commit 6a80022b7f7 on dispatch branch)

- `ansible/files/tony-omen/user-units/ollama.service.d/` — NEW: verbatim
  copies of the three hand-installed drop-ins found live on tony-omen:
  `10-keepalive.conf` (OLLAMA_KEEP_ALIVE=-1 embed pin),
  `20-warm.conf` (ExecStartPost -> warm script), `models-path.conf`
  (OLLAMA_MODELS=/data/ollama-models — same drift class, NOT in the card
  brief but rebuild-critical). All sha256-verified byte-identical to live.
- `ansible/files/tony-omen/local-bin/ollama-warm-bge.sh` — NEW verbatim
  copy (0755) of the live warm script.
- `ansible/playbooks/tony-omen-user-services.yml` — owning surface chosen
  over tony-omen-services.yml/a new playbook (it already owns the
  user-unit layer incl. ollama.service). New `omen_user_dropins` var +
  dir-ensure/copy tasks (tag `dropins`), daemon-reload `changed_when`
  extended, read-only presence report. Copies ONLY the three named files
  — `60-chaba-ollama-tune.conf` (ollama-tune.yml) and
  `99-cpu-priority.conf` (systemd-governance.yml) in the same .d/ dir are
  untouched.
- `ansible/playbooks/tony-omen-base.yml` — `ollama-warm-bge.sh` added to
  `omen_userbin_scripts` (local-bin census codify pattern; census
  auto-classifies it `ansible-files` via the basename scan).
- `docs/ssot/infrastructure/ssot.audit.hosts.yml` — tony-omen
  ollama.service note now records the full drop-in ownership map and the
  OLLAMA_HOST verdict. ssot.jobs.yml needed no change — no new job/timer
  surface (warm runs via ExecStartPost inside the unit; models via the
  existing catalog playbook).
- `docs/ssot/jobs/infrastructure/2026-12-06-omen-ollama-embed-codify.yml`
  — job trail with findings/decision/verify/rollback/lessons.

## Spec items

- (a) owning surface: tony-omen-user-services.yml extended; drop-ins are
  declared files under ansible/files/tony-omen/.
- (b) warm script moved into ansible/files/tony-omen/local-bin/ +
  declared in omen_userbin_scripts (the local-bin manifest); census picks
  it up automatically.
- (c) models: already declared — bge-m3 + nomic-embed-text in
  ssot.ollama-models.yml under tony-omen; ollama-models.yml (ollama_managed)
  does the idempotent /api/tags diff -> /api/pull converge. Verified:
  `live=8 declared=8 missing=[] extras=[]`, DRIFT-AUDIT drift=no.
- (d) verified live on tony-omen: `systemctl --user cat ollama.service`
  shows all five drop-ins; POST /api/embed bge-m3 = 200 in 0.413s (<500ms);
  /api/ps shows bge-m3:latest size_vram=664000265 (>0); ollama 0.40.3.
- (e) declare-verify symmetry: audit.hosts.yml updated in the same
  change; jobs.yml untouched (nothing to declare there).
- OLLAMA_HOST: NOT touched — verified deliberate. ufw active with
  DEFAULT_INPUT_POLICY=DROP; from tony-dell (same LAN) both omen LAN IPs
  :11434 time out while tailnet consumers (idc03 embed-pool-shim,
  LiteLLM 100.75.102.88:11434) work. 0.0.0.0 + ufw = tailnet-only.

## How to verify

- `cd ansible && ../scripts/ansible-run.sh playbooks/tony-omen-user-services.yml --limit tony-omen --check --diff`
  → ok=8 changed=1: only delta is drop-in mode 0664->0644 (content
  byte-identical; auto-applies via converge-check CONVERGES).
- `../scripts/ansible-run.sh playbooks/tony-omen-base.yml --limit tony-omen --check --diff`
  → ok=16 changed=0 (apply-gated tasks skip under --check).
- `../scripts/ansible-run.sh playbooks/ollama-models.yml --limit tony-omen`
  → DRIFT-AUDIT drift=no.
- Live: `ssh tony-omen 'systemctl --user cat ollama.service'` shows the
  drop-ins; `curl -X POST 127.0.0.1:11434/api/embed -d '{"model":"bge-m3","input":["x"]}'`
  returns 200; `/api/ps` shows bge-m3 size_vram>0.

## Notes

- No live mutation performed — dispatch is codify-only; the trivial
  0664->0644 mode tighten lands via converge-check's governed auto-apply.
- con01's ~/.ssh/known_hosts lacked the tailnet-IP entry for tony-omen
  (only the `tony-omen` alias existed); appended 100.75.102.88 keys after
  verifying they match the alias entries — required for ansible runs.

lessons:
- ansible connects to inventory ansible_host (tailnet IP), not the ssh-config alias — con01's known_hosts had 'tony-omen' but not 100.75.102.88; ansible failed host-key verification until the IP keys were appended (verified identical to alias entries first).
- Verbatim codify (no 'Managed by' header) keeps --check --diff at zero content delta; managed headers belong on generated content.
- systemd drop-in dirs accumulate files owned by DIFFERENT playbooks (ollama-tune, systemd-governance, this one) — copy tasks must name files, never sync the whole .d/ directory.
- ufw INPUT DROP made omen's 0.0.0.0:11434 tailnet-only in practice — verify reachability from a LAN peer before assuming a wildcard bind is exposed.
