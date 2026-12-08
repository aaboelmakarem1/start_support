# Phase 1 report: Core Foundation on Helpdesk v16 (Start Support)

**Date:** 2026-12-08 · **Site:** `start.erp` (test) · **App:** `start_support` (Helpdesk 16.3.0, Frappe 16.63.1, ERPNext 16) · **Author:** Claude Code for Ahmed
**Plan:** `docs/phase-1-plan.md` · **Specs:** `docs/specs/1.1` to `1.5` (all approved by Ahmed, 2026-12-07/08)

## 1. Result

**Phase 1 is complete on `start.erp`, with one condition before any real use: an outgoing email account.**

- The exit criterion is met: one ticket (**ticket **0011****) went through the full lifecycle (create → triage → assign → in progress → pending customer → customer reply → resolve → reopen → resolve → close), each step by its real role (Customer Service, Team Leader, Technical, customer portal user), and every step wrote its Ticket Events. The 3 negative checks (plus a 4th, stronger tenant check) were refused. Full automated suite: 168 tests OK, 0 skipped (2026-12-08, after the stepper fix).
- **Condition (new finding, R-E2b):** with no outgoing email account, a customer's portal reply on an *assigned* ticket fails with a server error and is not saved (Helpdesk emails the assignees first; upstream issue U-2). Steps U6–U10 were therefore run with `mute_emails` set in `start.erp`'s own site config for the run and removed afterwards (option approved by Ahmed on 2026-12-08). Agent email replies are refused for the same reason (R-E2, U5). Pre-launch item 9 makes an outgoing account mandatory.
- **One defect found and fixed in the run:** the stepper showed "Triaged" as skipped when a ticket was routed and auto-assigned before it was set to Triaged. Fixed in `api.ticket_progress` with a regression test (fails on the old code, passes now).
- The UAT took 3 attempts plus a resume on the same ticket; §4 says why. All were on ticket ticket **0011**: no other ticket was created.

Evidence types used below: **[test]** = an automated test in `start_support/tests/` (name given); **[run]** = the UAT run on ticket **0011** (§4); **[browser]** = a headless-browser check or screenshot; **[record]** = a spec build record or a query on `start.erp`. Nothing below is assumed unless it says so.

## 2. Exit criterion (PRD §22)

> "A complete basic ticket lifecycle works securely, on `start.erp`, proven by automated tests."

| Part | Evidence | Verdict |
|---|---|---|
| Complete basic lifecycle | [run] U1–U10 on ticket **0011**; [test] `TestAllowedTransitions`, `TestReopenHistory.test_resolve_reopen_resolve_keeps_both_resolutions`, `TestCustomerReplies` | Met (U1–U10 all passed; U5 email reply refused as expected, R-E2) |
| Securely | [test] `test_permissions.py` (44 tests: scope, restricted fields, internal collaboration, attachments, desk access); [run] negative checks N1–N3 and the portal view in U6 | Met |
| On `start.erp` | Every command and the run used `--site start.erp` only | Met |
| Proven by automated tests | [test] full suite 168 tests OK, 0 skipped (2026-12-08, after the stepper fix) | Met |

## 3. Acceptance criteria per package

| Pkg | Criterion (plan) | Evidence | Verdict |
|---|---|---|---|
| 1.0 | Tests run green | [test] full suite 168 tests OK, 0 skipped (2026-12-08, after the stepper fix) | Met |
| 1.0 | The theme check passes | [test] `test_helpdesk_theme.py` (render `/helpdesk`, token links); [browser] `test_helpdesk_theme_browser.py` (3 headless checks: dark default and accent; workspace stepper, relabel, fonts, R5 colours; internal notes and status dots) | Met (not skipped: the web server was running) |
| 1.1 | AC-001: a valid ticket is created and linked | [test] `TestTicketDataModel.test_ac001_valid_ticket_created_and_linked`; [run] U1 (customer, tenant, contact set) | Met |
| 1.1 | Fixtures export only module "Start Support" | [record] `hooks.py` fixtures filtered by module; `fixtures/custom_field.json` 23 rows and `property_setter.json` 1 row, all module "Start Support", all `ss_` fields | Met |
| 1.2 | AC-002 tenant isolation | [test] `TestTicketScope` (11 tests incl. `test_list_scope_per_role`, `test_customer_get_refused_outside_scope`, `test_customer_count_and_export_follow_scope`) | Met |
| 1.2 | AC-008 internal content not exposed | [test] `TestInternalCollaboration`, `TestCustomerAddresses` (10), `TestRestrictedFields.test_ticket_event_hides_snapshot`; [run] U6: the portal shows no internal note | Met (screenshot `uat-06a`: the customer sees "Awaiting Response" and all customer messages, not the Team Leader's internal note) |
| 1.2 | AC-009 technical resolution restricted | [test] `TestRestrictedFieldMatrix` (4), `TestRestrictedFields` (5); [browser] 1.3 check: Customer Service sees User Resolution, not Technical Resolution | Met |
| 1.2 | AC-013 attachments follow the parent | [test] `TestAttachments` (3) | Met |
| 1.2 | AC-014 Desk restriction | [test] `TestDeskAccess` (4) | Met |
| 1.3 | AC-015 critical actions traceable | [test] `TestCreatedEvent`, `TestAssignmentEvents`, `TestOtherFieldEvents`, `TestServerPaths`, `TestTicketEventAppendOnly`, `TestDeleteBlock`; [run] every UAT step wrote its events (§4) | Met (16 events on 0011, each with actor and actor type; see §4) |
| 1.3 | AC-018 reopen keeps the history | [test] `TestReopenHistory` (2); [run] U8 Reopened event | Met (U8: Reopened event, rule T10, keeps `resolution_details`, `resolution_date` and `previous_status` of the first resolution; the second Resolved event in U9 is added, not replacing) |
| 1.3 | Invalid transitions rejected by API and UI | [test] `TestRefusedTransitions.test_every_pair_outside_the_matrix_is_refused` (every pair), `test_allowed_pair_by_a_role_not_allowed`, `TestRequiredFields`; [browser] 1.3 check: refusal messages in the status menu; [run] N1, N3 | Met (N1: 403 "You cannot change Status after the ticket is raised"; N3: 417 "You cannot change the status from Closed to Cancelled. Allowed: Open.") |
| 1.4 | The client cannot set the tenant | [test] `TestTicketDataModel.test_client_cannot_set_server_owned_fields`; [run] N2 | Met (N2: 417 link refusal for a made-up tenant; N2b: Customer Service clearing the tenant → 403 "Tenant can only be set by the system.", value unchanged) |
| 1.4 | A project default is applied | [test] `TestProjectDefault` (tenant default; the customer's single active project; none when several) | Met |
| 1.5 | Ahmed reviews screenshots against the canvas; differences are listed | [record] `docs/specs/1.5-screenshot-differences.md`; Ahmed accepted 1.5 on 2026-12-08 with 3 fixes, built and tested (spec §16) | Met |
| 1.6 | All tests above, plus the manual UAT for one full lifecycle as agent, team leader and customer | [test] 168 tests OK, 0 skipped (2026-12-08, after the stepper fix); [run] `docs/uat/phase-1-uat-lifecycle.md` executed on ticket **0011** as Customer Service, Team Leader, Technical and the customer portal user | Met, with R-E2/R-E2b (email) recorded |
| 1.6 | The report has evidence for each check | This document | Met |

## 4. UAT run record

**Executed:** 2026-12-08, 02:08–02:25 (server time), on `start.erp`, ticket **0011** "SS-TEST 1.6 UAT full lifecycle", tag **SS Test Data**, customer "SS Portal Test Customer", tenant `ss-portal-test`, team Billing. Driven through the same HTTP APIs the UI calls, with a real login session per user (CSRF token from the page); screenshots taken headless as each user, dark theme for agents. Driver and logs are local test tooling (not in git); screenshots `uat-*.png` are delivered with this report.

| # | User | Calls (HTTP) | Status → stage after | Events written | Result |
|---|---|---|---|---|---|
| U1 | Customer (portal) | ticket created in attempt 1 | Open → Received | Created (actor Customer) | Pass: customer and tenant set by the server |
| U2 | Customer Service | tag 200; classify + route (type, priority, category, product, team, Team Leader) 200; status Triaged 200 | Triaged → Assigned | Priority Changed; Assignment Changed (team Billing); Assignment Changed (TL, actor type **System**: Billing's round-robin rule); Status Changed Open → Triaged | Pass. Note: the stage went to Assigned, not Routed, because the rule auto-assigned the TL (see notes) |
| U3 | Team Leader | internal note 200; assign Technical 200 | Triaged → Assigned | Assignment Changed (Technical) | Pass: "Internal note" button, violet edge and "Internal" badge (`uat-03`) |
| U4 | Technical | status In Progress 200 | In Progress → In Progress | Status Changed | Pass |
| U5 | Technical | email reply **417** "Unable to send email. Please setup default outgoing email account." (expected, R-E2); status Replied 200 | Replied → Review | Status Changed | Pass as expected: header shows "Pending Customer" with the blue dot (`uat-05`) |
| U6 | Customer (portal) | reply 200 (with `mute_emails`; without it **500**, R-E2b) | Open → In Progress | Status Changed Replied → Open (actor Customer) | Pass: before the reply the portal showed "Awaiting Response" and no internal note (`uat-06a`) |
| U7 | Technical | User + Technical Resolution 200; status Resolved 200 | Resolved → Resolved | Status Changed; Resolved (T7) | Pass |
| U8 | Customer (portal) | reply 200 | Open → In Progress | Status Changed; Reopened (T10, earlier resolution kept) | Pass: "Reopened ×1" beside the stepper |
| U9 | Technical | User Resolution 200; status Resolved 200 | Resolved → Resolved | Status Changed; second Resolved | Pass |
| U10 | Customer Service | status Closed 200 | Closed → Closed | Status Changed | Pass: agent stepper complete (`uat-10a`); customer sees Closed (`uat-10b`, light portal theme unchanged) |

| # | Negative check | Result |
|---|---|---|
| N1 | Customer sets status on the closed ticket via API | Refused, 403 "You cannot change Status after the ticket is raised" |
| N2 | Customer Service writes tenant "x" via API | Refused, 417 "Could not find Tenant: x" (a link check, so weak evidence; hence N2b) |
| N2b | Customer Service clears the tenant via API | Refused, 403 "Tenant can only be set by the system."; tenant unchanged |
| N3 | Technical: Closed → Cancelled | Refused, 417 "You cannot change the status from Closed to Cancelled. Allowed: Open." |

**Notes on the run (facts, in order):**
1. **Attempt 1** created ticket 0011 (U1) but every agent call failed with 400 "Invalid Request": a bug in the test driver (it did not read the agent page's CSRF token). Fixed in the driver; nothing in the app changed. The customer replies of that attempt were accepted (the ticket was Open and unassigned), so 0011 carries 2 extra customer messages.
2. **Attempt 2** (same ticket): triage was refused because the Team Leader test user was not a member of team Billing ("… is not a member of team Billing", a 1.1 rule working), and Category/Product master data had to be created first ("SS Test Category (UAT)", "SS Test Product (UAT)", by the Support Manager). The TL test user was added to HD Team Billing. Side effect: Billing's round-robin rule now has that user as its only member, so new Billing tickets are auto-assigned to the TL test user on `start.erp`. 2 more customer messages were added while the ticket was Open.
3. **Attempt 3** (same ticket): U2–U5 passed; U6 stopped with HTTP 500 (R-E2b). The reply was rolled back (status stayed Replied).
4. **Resume at U6** with `mute_emails = 1` in `sites/start.erp/site_config.json` only (common config untouched; `ama.erp` untouched). U6–U10 and the negative checks passed. Afterwards the key was removed (site config byte-for-byte as before, checked) and the 2 muted notices in the Email Queue (to `ss.tl.test@example.com`, `ss.tech.test@example.com`) were set to **Cancelled**; they were never sent. Email Queue before the run: 0 rows.
5. **Error Log:** 0 new entries since the run started (02:08:52).
6. **Stepper defect:** the final stepper showed Triaged dimmed (skipped). Cause: the status change to Triaged came after routing and auto-assignment, so its event is stored at stage Assigned, and the "skipped" display (1.5 optional fix) only looked at stored stages. Fixed: a Status Changed event also counts the stage its status stands for. Test `TestTicketProgress.test_triaged_after_routing_is_done_not_skipped`. Screenshots `uat-02` to `uat-10a` were taken before the fix (Triaged dimmed); `uat-10c` is after it.
7. **Not an event, by design:** the internal note in U3 is a comment and appears in the timeline; it writes no Ticket Event (Spec 1.3 event list).
8. **Helpdesk behaviours seen, unchanged:** in the portal the customer sees the Helpdesk customer labels ("Awaiting Response") and Helpdesk's own status colours; SLA "First response" shows "On hold" while Replied.

## 5. Open risks

| ID | Risk | Effect | Mitigation / owner |
|---|---|---|---|
| R-E2 | **No outgoing email account on `start.erp`.** Helpdesk refuses an agent's email reply ("setup default outgoing email account") because agent-reply emails are on. | Agents cannot reply to customers by email on this site; in UAT step U5 the reply was refused and the status was set by hand. | Configure an outgoing account on the target site before UAT with real mail (pre-launch item 9). Ops. |
| R-E2b | **Portal replies fail on assigned tickets without an outgoing account** (upstream U-2): HTTP 500, the reply is not saved. | Customers cannot answer on `start.erp` once a ticket is assigned. | Same fix as R-E2 (pre-launch item 9). For test runs only: `mute_emails` in that site's own config, removed afterwards. Ops. |
| R1 | Shared bench with the live `ama.erp` site: builds and migrations share infrastructure | Outage risk during builds | Decision D5 (separate bench before Phase 2). Ahmed. |
| V1 | Our UI additions (stepper, relabel, internal-note marking, colour mapping) rely on Helpdesk markup (`#app-header`, `.comm-area`, `data-type="comment"`, dot classes) | A Helpdesk upgrade can make them silently do nothing | By design they fail safe; the browser checks fail loudly; runbook step after every Helpdesk update. Dev. |
| G4 | HD Settings brand (name, favicon) also reaches the customer portal | Unapproved lockup visible to clients | Approve the lockup or set client values before client use (runbook). Ahmed. |
| E-1 | No RediSearch on this bench's Redis | Helpdesk search untestable; search leak test open | Pre-launch item 1, on a separate bench. Dev/Ops. |
| R3 | Helpdesk dashboards count all tickets for any agent | Counts outside scope | Phase 6 reporting. Ahmed. |
| R4 | An internal comment's upload sits on the ticket until posted | Brief exposure window to agents in scope (not customers) | Pre-launch item 4. Dev. |
| R7 | Customer CC addresses visible to other users of the same ticket | Accepted (decision P7) | Review before launch. Ahmed. |
| D6 | AGPL legal review | Licence obligations of building on Helpdesk | Before any client use. Ahmed. |
| — | Phase 1 has no SLA engine | "Due in" texts are Helpdesk's own SLA; no 25% rule, no escalation | Phase 2 (out of scope for Phase 1). |

## 6. Pre-launch checklist (status 2026-12-08)

Source of truth: `docs/pre-launch-checklist.md` (updated with this report). Open items:

| # | Item | Owner | Status |
|---|---|---|---|
| 1 | Search API leak test (needs RediSearch, gap E-1) | Dev | Open |
| 2 | R7 customer CC addresses visible on the same ticket | Ahmed | Accepted for now; review |
| 3 | R3 dashboards count all tickets | Ahmed | Open (Phase 6) |
| 4 | R4 internal comment upload window | Dev | Open |
| 5 | `block_endpoints` must stay on in production | Ops | Open |
| 6 | Data retention / anonymisation policy (S7) | Ahmed | Open |
| 7 | AGPL legal review | Ahmed | Open |
| 8 | Brand lockup approved, or HD Settings brand fields set to client values, before client use (G4) | Ahmed | Open |
| 9 | **Outgoing email account configured and tested** on the target site: agent email reply works (R-E2) and a portal reply on an assigned ticket succeeds (R-E2b). Then re-run U5 and U6 with real delivery to test addresses. | Ops | **Open (new, blocks real use)** |
| 10 | Review Billing's assignment rule membership on any site cloned from `start.erp` (test user added in UAT) | Ops | Open (new) |

Environment gaps: **E-1** no RediSearch; **E-2** no outgoing email account on `start.erp`.

## 7. Upstream issues

Source: `docs/upstream-issues.md`.

| ID | App | Issue | Our impact | Status |
|---|---|---|---|---|
| U-1 | Helpdesk 16.3.0 | Portal new-ticket page logs `ReferenceError: pageActionLabel is not defined` | Console error only | Logged, not fixed |
| U-2 (new) | Helpdesk 16.3.0 (`937f42f45`) | `HDTicket.send_reply_email_to_agent` wraps any mail error in `frappe.throw(_(e))`. With no outgoing account, `_()` gets the exception object, and the response fails with HTTP 500 "TypeError: Type is not JSON serializable: OutgoingEmailError". The customer's portal reply is rolled back. It only happens when the ticket has an assignee and "reply email to agent" is on. | Customers cannot reply on assigned tickets until an outgoing account exists (R-E2b). Covered by pre-launch item 9; we do not patch Helpdesk. | Logged, not fixed. Report to Helpdesk. |

## 8. Commits (local, not pushed)

| Commit | Package |
|---|---|
| `8316c5d` | 1.0 setup: design handoff, CLAUDE.md, test skeleton |
| `ceed831` | 1.0 headless colour check of the themed agent UI |
| `bc730ee` | 1.1 data model |
| `714981b`, `5c1a2fd` | 1.2 roles and permission matrix; follow-ups |
| `fc15880`, `0bce87a` | 1.3 state machine, events, stepper; acceptance follow-ups |
| `d740def` | 1.4 customer, tenant and project mapping |
| `bba79e2`, `0644a38`, `1a3b8f2` | 1.5 agent workspace UI; logo tile and screenshot review; acceptance fixes |
| (this commit) | 1.6 verification: stepper fix from the UAT, UAT script, this report, checklist and upstream updates |
