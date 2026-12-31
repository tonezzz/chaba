# Dispatch Outcome: nondevin-session-end-capture

Documented and wired the session-end durable-pointer contract for non-Devin agent lanes (`opencode`, `antigravity`, `claude`, `hermes`):

- **Prompt templates**: Added the session-end durable-pointer contract ("session end MUST leave a durable pointer: repo commit, card comms, or focus-inbox entry; MDDB-only writes are index, not store") to `scripts/devin/agy-dispatch.sh` (`prompt.txt` template) and `scripts/devnest/opencode_profiles.py` (`agent_prompt()` lane rails).
- **Close-out artifact summary & OPS-3732 pairing**: Added `_nondevin_artifact_summary()` and `emit_nondevin_inbox_summary()` in `scripts/board/dispatch_repos.py`, and wired `_nondevin_artifact_summary()` into `close_out_notes()` so non-Devin session close-out emits a `session-end artifact summary (<executor>): ...` card comment (and flags empty/unlanded sessions with a pointer to the OPS-3732 `mddb-ref-artifact-landing-audit` detection net).
- **Runner tooling manifest**: Updated `sha256` pins for `dispatch_repos` and `agy_dispatch` in `scripts/devin/runner-tooling.manifest.json`.
- **Verification**: `python3 tests/board/test_runner_tooling_contract.py` (24 tests, OK) and synthetic `close_out_notes()` checks for `opencode` and `antigravity` sessions passed.

```yaml
spec_coverage:
  - item: "(a) Document session-end durable-pointer contract in dispatch/runner prompt templates"
    status: done
    note: "Added to scripts/devin/agy-dispatch.sh and scripts/devnest/opencode_profiles.py"
  - item: "(b) Extend session-end/close-out path for opencode/antigravity to emit focus-inbox or card comment summary"
    status: done
    note: "Added _nondevin_artifact_summary + emit_nondevin_inbox_summary in scripts/board/dispatch_repos.py, wired into close_out_notes()"
  - item: "(c) Pair with OPS-3732 landing audit as the detection net"
    status: done
    note: "Empty/unlanded non-Devin close-out summary explicitly references OPS-3732 landing audit"
  - item: "Done when: test OC/opencode session end produces a visible focus-inbox or card artifact without human prompting"
    status: done
    note: "Verified close_out_notes() emits session-end artifact summary for opencode and antigravity"

lessons:
  - "Both dispatch_repos.py and agy-dispatch.sh are pinned in scripts/devin/runner-tooling.manifest.json; test_runner_tooling_contract.py enforces updating both sha256 hashes in the same commit."
```
