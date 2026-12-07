# CLAUDE.md: start_support

Start Support is built on Frappe Helpdesk as this separate app (`required_apps = ["helpdesk"]`).
Product requirements: `~/start-support-docs/docs/PRD.md` (v2.0). Phase records: `~/frappe-bench/docs/` and `docs/` in this app.

## Ground rules

- Work only in `apps/start_support`. Never edit `apps/helpdesk` or `apps/frappe` (read them for reference only).
- Every bench command uses `--site start.erp`. Never touch `ama.erp` (live JSD site) or `jsd-test.localhost`.
- Build with `bench build --app start_support` only.
- Commit locally after each approved step. Never push.
- Custom Fields and Property Setters use the `ss_` prefix and module "Start Support"; they are exported as fixtures filtered by that module.
- UI work follows `design/CLAUDE.md`.

## Tests

```bash
cd ~/frappe-bench
bench --site start.erp run-tests --app start_support
```
Tests live in `start_support/tests/`. They run against `start.erp` (requires `allow_tests` in its site config).
