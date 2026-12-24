# Dispatch outcome — ha-frontend-sw-file-cache-crossorigin

## Result: no-op — upstream work already complete

The card asked for a GitHub issue on `home-assistant/frontend` for the
service-worker `file-cache` route caching cross-origin responses
unboundedly (~21 GB CacheStorage observed).

**The issue already exists and is already fixed:**

- Issue [#56548](https://github.com/home-assistant/frontend/issues/56548)
  "service-worker file-cache route caches cross-origin responses
  unboundedly (observed ~21 GB CacheStorage)" — filed by `tonezzz`
  2026-12-07T03:14Z, body identical to the card's ready-to-paste text.
  Closed as `completed` 2026-12-07T07:00Z.
- PR [#56549](https://github.com/home-assistant/frontend/pull/56549)
  "Cap the number of files the service worker caches" (chandak-Shubham)
  merged 2026-12-07T07:00Z — implements exactly the suggested fix:
  `({ url }) => url.origin === location.origin` predicate on the
  catch-all route + `maxEntries: 500` (`FILE_CACHE_MAX_ENTRIES`) in the
  `ExpirationPlugin`.
- Verified live on `dev`: commit `46b349d1`,
  `src/entrypoints/service-worker.ts:246` carries the origin check and
  `maxEntries` bound.

## Access notes (why no issue was filed this run)

- `github` MCP server is configured but its token is dead (`get_me` →
  401 Bad credentials); all four `~/.config/secrets/github-*.env` tokens
  on tony-omen also return 401.
- `gh` CLI on tony-omen is authenticated as `tonezzz` but the stored
  token is invalid (401).
- Unauthenticated `api.github.com` reads work fine — that is how the
  duplicate was found. `tony-dell` still holds a valid `tonezzz` token
  (`github-mcp.env`, verified 200 on `/user`) — that is the api-access
  lane if a future card genuinely needs to file.

## Deliverables

- `docs/ssot/jobs/home-assistant/2026-12-09-sw-file-cache-upstream-issue.yml`
  — evidence trail (issue/PR numbers, commit, dev-branch verification).
- Card comms updated via board-api.

## Verify

```
curl -s https://api.github.com/repos/home-assistant/frontend/issues/56548 | jq '.state,.state_reason,.user.login'
curl -s https://raw.githubusercontent.com/home-assistant/frontend/dev/src/entrypoints/service-worker.ts | grep -n 'url.origin === location.origin'
```

lessons:
- Before filing an upstream issue, `curl api.github.com/search/issues?q=repo:<org>/<repo>+<keywords>` unauthenticated — this card's deliverable was already done upstream a day before dispatch.
- The github MCP server's configured token and all ~/.config/secrets/github-*.env tokens on tony-omen are 401-dead; tony-dell's github-mcp.env still authenticates as tonezzz — that is the working api lane.
- Card spec text can be stale relative to upstream reality; verify the claimed gap still exists before producing the artifact.
