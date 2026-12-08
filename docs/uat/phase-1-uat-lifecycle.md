# Phase 1 UAT script: one full ticket lifecycle

**Plan package:** 1.6 (Phase 1 verification). **Site:** `start.erp` (test). **Version:** 2026-12-08.
**Goal:** one ticket goes through create → triage → assign → in progress → pending customer → customer reply → resolve → reopen → resolve → close, with each step done by the role that does it in real work, and each result checked in the UI and in the Ticket Events.

## Before you start

| Item | Value |
|---|---|
| Users | Customer Service `ss.cs.test@example.com`, Team Leader `ss.tl.test@example.com`, Technical `ss.tech.test@example.com`, customer portal user `ss.portal.test@example.com` (contact "SS Portal Test", customer "SS Portal Test Customer", one tenant `ss-portal-test`). Passwords: the local test-user file (never shared). |
| Master data | One active Support Category and one active Support Product (triage requires both). For this run: "SS Test Category (UAT)" and "SS Test Product (UAT)", created by the Support Manager. |
| Team | "Billing". The Team Leader reaches the ticket through the ticket's **Team Leader** field (`ss_lead_user`), set at triage. |
| Test data | Use ONE new ticket and tag it **SS Test Data**. Do not delete it afterwards (tickets with events cannot be deleted, by design). |
| Email | The site needs a working outgoing email account. Without one, U5's email reply is refused and U6's portal reply fails (upstream U-2). On a test site without an account, set `mute_emails` in **that site's own** `site_config.json` for the run and remove it afterwards; never in the common config. |
| Agent UI | `/helpdesk/tickets/<id>`. Customer portal: `/help/my-tickets/<id>`. Dark theme. |

## Steps

Each step: do the action as the named user, then check the "Expected" column. "Stepper" is the progress bar under the ticket header (✓ done, ● current, dimmed = skipped).

| # | User | Action (UI) | Expected |
|---|---|---|---|
| U1 | Customer (portal) | Help portal → New ticket → subject "SS-TEST 1.6 UAT full lifecycle", a description → Create ticket | Ticket created, status shown to the customer as "Open". In the agent UI: customer "SS Portal Test Customer" and tenant `ss-portal-test` filled by the server; a Created event; stepper at Received. |
| U2 | Customer Service | Open the ticket. Add the tag "SS Test Data". Set Ticket Type, Priority, Category, Product; Team "Billing"; Team Leader = the TL user. Status → **Triaged** | Status Triaged; events Status Changed (Open → Triaged) and Assignment Changed (team). Stepper: Received ✓, Triaged ✓, Routed ●. Triage is refused while Category or Product is empty. |
| U3 | Team Leader | Open the ticket (visible through the Team Leader field). **Internal note**: "please check the sync job logs". Assign to the Technical user. | The composer button reads "Internal note"; the editor shows the violet edge and "Only Start Dynamics staff will see this". The note shows in the timeline with the violet edge and an "Internal" badge. Assignment Changed event; stepper Assigned ●. |
| U4 | Technical | Status → **In Progress** | Status In Progress (lime dot); stepper In Progress ●. |
| U5 | Technical | Reply to the customer by email; then status → **Pending Customer** | On `start.erp` the email reply is refused ("setup default outgoing email account"): there is no outgoing email account (environment gap E-2). The status menu shows "Pending Customer" (stored as Replied, blue dot); stepper Review ●. |
| U6 | Customer (portal) | Open the ticket. Check what is shown. Reply "It stopped at 02:10". | Before the reply: the customer label for Replied ("Awaiting Response"), **no internal note** visible. After the reply: the ticket returns to Open (rule T6); Status Changed event by the Customer; stepper In Progress ● (still assigned). |
| U7 | Technical | Fill **User Resolution** and **Technical Resolution**; status → **Resolved** | Status Resolved; Resolved event; stepper Resolved ●. Resolving without User Resolution is refused. |
| U8 | Customer (portal) | Reply "It stopped again this morning" | Ticket reopened to Open; Reopened event that keeps the earlier resolution in its history; stepper back to In Progress; "Reopened ×1" shown beside the stepper. |
| U9 | Technical | Update User Resolution; status → **Resolved** | Status Resolved; a second Resolved event. |
| U10 | Customer Service | Status → **Closed** | Status Closed; stepper Closed ● with earlier stages ✓ (skipped ones dimmed). Customer sees the ticket closed. |

## Negative checks (during the run)

| # | User | Action | Expected |
|---|---|---|---|
| N1 | Customer | Change the status of the closed ticket through the API | Refused |
| N2 | Customer Service | Write the tenant field through the API | Refused (tenant is set by the server only) |
| N3 | Technical | Closed → Cancelled | Refused (only Team Leader or Support Manager cancel, and not from Closed) |

## Results

Executed 2026-12-08 on `start.erp`, ticket **0011**: all steps and negative checks passed (U6–U10 with a site-level email mute). See §4 "UAT run record" in `docs/phase-1-report.md` (per-step results, attempts, screenshots `uat-*.png`).
