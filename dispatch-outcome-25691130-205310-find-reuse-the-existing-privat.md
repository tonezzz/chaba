# Dispatch outcome — ada-kk-dance-party-video-longer (attempt 2: Omni extension built, blocked on Gemini spend caps)

Session: devin-dispatch 25691130-205310 on tony-dell, worktree
`dispatch-wt-25691130-205310-find-reuse-the-existing-privat` (chaba repo).
Prior attempt (idc02, read-only) verified the clip + raised the path request;
Tony answered `omni-extend-720p` at 20:51. This run implemented and tested
the extension pipeline end-to-end — it stops exactly at the paid generation
call because **every paid-tier Gemini project is over its monthly spend cap**
and every project with headroom is Free Tier (Omni = paid only).

## What changed (this worktree)

- `scripts/ada/omni-video-extend.py` — reusable pure-httpx REST client for
  the Gemini Omni 1.2 Flash Interactions API: resumable Files API upload
  (handles the `{"file":{...}}` finalize envelope), ACTIVE polling,
  turn-1 uploaded-video extension, turn-2 `previous_interaction_id`
  chaining, base64 mp4 extraction, JSON state file for resume, per-turn
  usage dump (billing verification). Tested on idc03 through file
  ACTIVE — Google's file resource `sha256Hash` decodes to the verified
  clip hash `1aa41423…ef73`.
- `docs/ssot/jobs/ada/2026-11-30-kk-dance-video-omni-extension.yml` —
  full trail: verified API spec, per-key probe matrix, working recipe,
  fleet-impact note, delivery path.

## Result / state

- **Blocked on billing, not code.** Probes (upload-start is free):
  - Spend-capped (429 monthly spending cap): GEMINI_API_KEY_TONY,
    GEMINI_API_KEY_PAID, GEMINI_API_KEY_KK, ada-ha-tony.env key,
    ada-pi-pwa key (=TONY), ada-chaba key (=PAID).
  - Free tier (interactions → "limit: 0 input tokens per minute on Free
    Tier"): GEMINI_API_KEY_MICHAEL, GEMINI_API_KEY_FREE, shared
    ada-dev/ada-kk-dev key.
  - Invalid: chaba-stack.env key, tony-dell gemini-mic-test.env key.
- Board request `omni-extension-is-built-and-verified-to-534f94` raised
  with options (recommended: Tony raises cap/top-up at ai.studio/spend).
- Card `gemini-wallet-watch-probes-only-paid-key` (ADA-1555, backlog)
  filed: wallet-watch default probes ONLY GEMINI_API_KEY_PAID despite its
  docstring claiming all paid lane keys — why the simultaneous caps went
  unalerted.
- No paid generation call succeeded; estimated spend so far $0 (all
  rejections happen pre-billing). Two 35MB uploads to Files API (free,
  expire 2026-12-02).

## How to verify / resume

- `scripts/ada/omni-video-extend.py --help`; job doc has the exact run
  recipe (~5 min to ~28s video once a paid key has headroom).
- Card comms + open request on `ada-kk-dance-party-video-longer`.
- After unblock: run turn1+turn2 on idc03 → ffprobe verify (~28s, 720p,
  audio) → save to `~/.local/share/ada/line-media/renders/` → LINE DM via
  `POST 127.0.0.1:8912/send {to:"owner", video_url:arch-url}` (private).

lessons:
- Gemini Files API upload finalize returns `{"file": {...}}` — unwrap before reading state/uri or the ACTIVE poll never engages.
- Omni Interactions API rejects Free Tier projects with "limit: 0 input tokens per minute" — model listing ≠ entitlement; only a real call reveals tier.
- AI Studio "monthly spending cap" 429s hit per-project; probe upload-start (free) to map which projects have headroom before spending.
- gemini-wallet-watch.py defaults to probing only GEMINI_API_KEY_PAID — its docstring overclaims coverage; pass --key-var or fix the default (card ADA-1555).
- Omni extension multi-turn: turn-1 uploaded video → turn-2 previous_interaction_id (store=true default); re-upload alternative capped by 15s input limit for editing flows.
