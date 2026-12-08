# Runbook: Start Support (operations notes)

Short, task-level notes for whoever runs a Start Support site. Each item links to the record
that raised it. Started 2026-12-08 (1.5 acceptance, fix 3). Every command is for the site it
names; on this bench that is `start.erp` only.

## After install or upgrade

| Task | How | Source |
|---|---|---|
| Migrate and build | `bench --site <site> migrate` then `bench build --app start_support`. `after_migrate` re-applies roles, ticket permissions, template rows, statuses and their order and colours, brand (only empty fields), the "Pending Customer" translation and the project form script. | `setup/install.py`, `setup/workspace.py` |
| Run the tests | `bench --site <site> run-tests --app start_support` (needs `allow_tests`, and `bench start` for the browser checks, which otherwise SKIP: a skip means "not checked") | app `CLAUDE.md` |
| After a Helpdesk update | Run the full suite. The browser checks guard the `/helpdesk` override, the stepper anchor (`#app-header`), the composer (`.comm-area`) and the timeline rows (`data-type="comment"`). If a check fails, the stepper and markings silently do nothing (by design); fix the selector in `public/js/ticket-stepper.js` or `helpdesk-theme.css`. | Spec 1.5 §12 V1 |

## Known one-time actions

| Item | Action | Source |
|---|---|---|
| Helpdesk "Getting started" panel | It opens by itself for managers (Support Manager / Agent Manager). **There is no site-level switch**: Helpdesk/Frappe keep the state per user (`User.onboarding_status`, plus the browser's local storage). An admin clicks **Skip all** once in the panel; every other manager does the same once. Agents without the manager role never see it. | 1.5 acceptance fix 3 (verified in `frappe/ui/src/components/Onboarding/onboarding.ts`, `frappe/onboarding.py`, `helpdesk/desk/src/components/layouts/Sidebar.vue:201`) |
| Brand before client use | HD Settings `brand_name`, `brand_logo` and `favicon` also reach the customer portal (`/help`). Before any client uses the portal, the final lockup must be approved, or the three fields set to the approved client-facing values. Clearing them is not enough: the next migrate fills empty fields again (`ensure_brand`); a value set by hand is never overwritten. | Spec 1.5 G4 |

## Customers, tenants, projects

| Item | Action | Source |
|---|---|---|
| ERPNext Customer without HD Customer | Use our backfill, dry run first: `bench --site <site> execute start_support.mapping.backfill_customers` (prints the plan), then `--kwargs "{'dry_run': 0}"`. | Spec 1.4 M1 |
| **Never press Helpdesk's "Sync customers" button** | It also creates ERPNext Customers from any unlinked HD Customer (risk N1). The backfill plan lists unlinked HD Customers for review instead. | Spec 1.4 M1, N1 |
| "Tenant required" | Switches on by itself with a customer's first Support Tenant; only a Support Manager can turn it off. | Spec 1.4 M3 |

## Email

| Item | Action | Source |
|---|---|---|
| No outgoing email account | Agent email replies are refused and customer portal replies on assigned tickets fail (HTTP 500, upstream U-2). Configure an outgoing account before real use. On a test site only, `bench --site <site> set-config mute_emails 1` for a test run, then remove the key. | Phase 1 report R-E2, R-E2b |

## Tickets

| Item | Action | Source |
|---|---|---|
| Stepper looks wrong | `bench --site <site> execute start_support.lifecycle.rebuild_stages` recomputes the stored stage from Ticket Events. | Spec 1.3 §7 |
| Tickets cannot be deleted once they have events | By design (audit trail). Cancel instead. | Spec 1.3 K-7 |
| "Pending Customer" | The status record is "Replied"; agents see "Pending Customer" (English Translation + list relabel). Do not rename the status. | Spec 1.5 U3 |
