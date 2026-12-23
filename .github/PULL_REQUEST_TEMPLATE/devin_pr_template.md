## Summary
<!-- what + why, in plain terms. Link the kanban card if this is card work. -->

Card: <!-- docs/ssot/kanban/cards/<id>.yml, or n/a -->
Dispatch/session: <!-- devin session URL or dispatch/<ts>-<slug> branch, if any -->

## Verification evidence
<!-- A "done" claim needs BOTH producer proof and consumer proof (OPS-0731 rule).
     e.g. unit active + endpoint 200 AND the actual page/surface a user touches. -->

- Producer:
- Consumer:

## Deploy / propagation notes
<!-- Which checkout(s) pick this up and when (hourly chaba-repo-sync / mirror sync),
     any service restarts or live mutations needed, rollback path. -->

## Test plan
- [ ] SSOT validation passes (`node scripts/ssot-validate-all.mjs`)
- [ ] <!-- add relevant checks (CI green, live verified, etc.) -->
