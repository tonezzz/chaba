"""Idempotent mutate() for push-dashboard.py — add the Report Ledger tab
to the tony-ha chaba-admin dashboard (card lab-report-delivery-digest).

Inserts a panel view (iframe -> /apps/report-ledger/, the static page that
reads GET /apps/board-api/report-ledger) immediately before the `hosts`
view. Re-running is a no-op.

  HASS_TOKEN=... python3 scripts/home-assistant/push-dashboard.py \
      https://tony-omen.taila0626a.ts.net:8123 chaba-admin \
      --mutate scripts/home-assistant/mutate-chaba-admin-report-ledger-tab.py
"""

REPORT_LEDGER_VIEW = {
    "title": "Reports",
    "path": "reports",
    "icon": "mdi:file-chart-outline",
    "type": "panel",
    "cards": [
        {
            "type": "iframe",
            "url": "https://tony-ha.surf-thailand.com/apps/report-ledger/",
        }
    ],
}


def mutate(config):
    views = config.get("views")
    if not isinstance(views, list):
        raise ValueError("chaba-admin dashboard has no views list")

    for i, view in enumerate(views):
        if view.get("path") == "reports":
            views[i] = {**view, **REPORT_LEDGER_VIEW}
            return

    for i, view in enumerate(views):
        if view.get("path") == "hosts":
            views.insert(i, dict(REPORT_LEDGER_VIEW))
            return
    views.append(dict(REPORT_LEDGER_VIEW))
