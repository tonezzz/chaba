# Retired Services and Apps

This directory is the durable, human-readable index for intentionally retired
services, apps, and public surfaces. Retirement keeps source, history, and
recovery material; it does not mean deleting useful data.

Each entry records the retirement scope, affected hosts/routes/consumers,
what remains active, retained artifacts, host-local rollback path, and a
reviewed restore sequence. The live-state declaration remains in the relevant
SSOT (especially `ssot.audit.hosts.yml` expected-absent entries); private
rollback copies stay on the affected hosts under
`~/.local/share/chaba/retired/<service>/<stamp>/`.

There is no separate fleet-wide retired-host registry yet. Retired services
are listed here; host lifecycle and expected-absent state remain in host SSOT.
Do not treat this index as current live state—verify the linked host SSOT and
runtime before restoring anything.

| Retired item | Date | Record |
| --- | --- | --- |
| Computer-vision YOLO | 2026-12-02 (verified 2026-12-04) | [computer-vision-yolo.md](computer-vision-yolo.md) |
| VNC websockify bridges | 2026-11-23 | [vnc-bridges.md](vnc-bridges.md) |
| Helm app | See record | [helm.md](helm.md) |
