# Start Support — Phase 2 plan (SLA & Routing on Helpdesk v16)

- **Status:** Proposed, 2026-12-08. Based on the Phase 1 report (Phase 1 closed, accepted by Ahmed on 2026-12-08, with the email condition, pre-launch item 9), PRD v2.0 §6.3, §6.6, §7.1, §8, §9, §10, §17.3, §22, §23.4, §24, and the Helpdesk code on this bench (`937f42f45`, 16.3.0).
- **PRD Phase 2 deliverables (§22):** SLA Policy, Working Schedules, SLA Instance, Escalation Engine, 25% Rule, Assignment History, Weighted Workload, Task Management.
- **Exit criterion (PRD §22):** "SLA and assignment scenarios pass functional and concurrency tests", on `start.erp`.
- **Out of scope for Phase 2:** customer-facing SLA display and the portal theme (Phase 3); webhooks, WhatsApp and duplicate-webhook handling (Phase 4, AC-006); internal chat (Phase 5); SLA and escalation reports and dashboards beyond the SLA Monitor (Phase 6); email delivery of escalations until an outgoing account exists (pre-launch item 9).
- **Marks used below:** **[verified in code]** = read in the code or checked on `start.erp` on 2026-12-08 (file given); **[assumed]** = believed true, checked in the step's spec; **[proposal]** = a design choice for Ahmed to approve.

## What Helpdesk already gives us, and where it falls short

| Need (PRD) | Helpdesk v16 today | Gap for Phase 2 | Mark |
|---|---|---|---|
| SLA policy, working schedule, holidays (§8.1) | `HD Service Level Agreement` with priorities (response and resolution `Duration`), `HD Service Day` rows (start, end, break), `HD Service Holiday List`, a Python `condition`, `default_sla`, `rank`. | No project scope field (only the `condition` expression), no routing target, no state thresholds, no escalation or notification rules. | [verified in code] `hd_service_level_agreement.json`, `hd_service_level_priority.json`, `hd_service_day.json` |
| Working-time calculation (§8.4) | `calc_time()` and `calc_elapsed_time()` skip non-working hours, breaks and holidays. | Usable as the base. They read the **live** policy (`self.priorities`, `self.holiday_list`). | [verified in code] `hd_service_level_agreement.py:350-430` |
| Policy snapshot (§8.2) | None. Each ticket save re-applies the current policy: "Against current targets, so an SLA change re-measures them." | **A policy change rewrites past commitments**, which §8.2 forbids. Needs the SLA Instance with a snapshot. | [verified in code] `hd_service_level_agreement.py:291` (docstring of `set_failed_by`), `apply()` at 209 |
| Pause (§8.4, AC-007) | Paused = a status with category "Paused" (on `start.erp`: Replied). `on_hold_since` is set; hold time is added to `total_hold_time` **only on resume**; `resolution_by` is blanked while on hold. | Works for the total, but the remaining time is unknown while paused, and pause periods are not recorded one by one. | [verified in code] `set_hold_time()` 252-279; status categories queried on `start.erp` |
| SLA states (§8.3) | `agreement_status`: First Response Due, Resolution Due, Paused, Failed, Fulfilled. Refreshed on save and by an **hourly** job (`update_sla_status_in_ticket`, Open-category tickets only). | No Warning or At Risk, and up to an hour late. | [verified in code] `handle_agreement_status()` 319; `hd_ticket.py:1713`; `helpdesk/hooks.py` `hourly_long` |
| SLA audit trail (§8.5) | None (only the ticket's version history). | SLA Event needed. | [verified in code] |
| Auto-assignment (§9.4, §9.5) | Per-team Frappe `Assignment Rule` (Round Robin, Load Balancing, Weighted Distribution) with an availability override: Active, then Away, then **Unavailable as a last resort, "so the ticket is never left unassigned"**. | No weighted workload by priority or tasks, no project or skill check. **The fallback contradicts §9.7** (keep unassigned, mark Failed / Needs Review). In the Phase 1 UAT, Billing's round-robin rule auto-assigned the Team Leader. | [verified in code] `helpdesk/overrides/assignment_rule.py:23-60`; Phase 1 report §4 note 2 |
| Race protection (§9.6) | Frappe's `assign_to.add` has no lock or idempotency key. | Must be built. | [verified in code] `frappe/desk/form/assign_to.py:45` |
| Our event log | `Ticket Event` with a **unique** `idempotency_key`. `ticket_events.add()` checks `exists()` then inserts. | Two concurrent writers with the same key: the second insert hits the unique index and raises; the caller's transaction is rolled back. The duplicate is prevented, but the error is not handled. Fix in 2.5. | [verified in code] `ticket_events.py:55-75`, `ticket_event.json:97-101`; the effect under real concurrency is [assumed], to prove in 2.10 |
| Tasks (§10) | No task DocType in Helpdesk. ERPNext `Task` exists, with `issue` (Link Issue), `project`, `exp_end_date`, `expected_time`, status Open / Working / Pending Review / Overdue / Template / Completed / Cancelled. | No HD Ticket link; statuses differ from §10 (no Blocked, no In Review; an automatic Overdue). | [verified in code] `erpnext/projects/doctype/task/task.json` |
| Stepper markers (§6.3) | Our stepper (1.5) shows completed, current and upcoming stages from Ticket Events. | Delayed and escalation markers were left for Phase 2. | [verified] Spec 1.5 §96, 1.3 §7 |
| Agent availability | `HD Agent.is_active`, `HD Agent.availability` → `HD Agent Status.category` Active / Away / Unavailable. | Reused for eligibility. | [verified in code] `hd_agent.json`, `hd_agent_status.json` |

## Ground rules for every step (give these to Claude Code)

- Work only in `apps/start_support`. Never edit `apps/helpdesk`, `apps/frappe` or `apps/erpnext`.
- Run every command with `--site start.erp`. Never touch `ama.erp` or `jsd-test.localhost`. If D5 is done (2.0), work in `~/start-bench`.
- Design before code (PRD §29): each step starts with a short spec in `docs/specs/2.x-….md`, which Ahmed approves before coding.
- One targeted build: `bench build --app start_support` (on the shared bench, off-hours).
- Every business rule gets a test; the concurrency tests (2.10) use real separate database connections.
- All time arithmetic goes through one backend service (`start_support/sla.py`). Client countdowns are display only (PRD §8.4).
- Commit locally after each approved step; never push.

## Work packages

| # | Package | What gets built | PRD | Acceptance |
|---|---|---|---|---|
| 2.0 | Separate bench (D5) | As `docs/specs/2.0-separate-bench.md`: new bench `~/start-bench`, Redis with search, `start.erp` moved by backup and restore, `ama.erp` untouched (proof record). | R1, E-1, §21.2 | Spec 2.0 §5 Phase C passes; untouched-proof record clean; full suite green on the new bench. |
| 2.1 | SLA data model and policy (spec, then build) | **Spec** `docs/specs/2.1-sla-data-model.md`. **Policy = HD Service Level Agreement, extended** [proposal, D-P2-1]: `ss_` fields on HD Service Level Agreement (projects as a Table MultiSelect, Warning % and At Risk % thresholds, escalation recipients, pause statuses read from status categories) and on HD Service Level Priority (`ss_routing_time` = T_allocated for the Team Leader). **New DocTypes:** **SLA Instance** (per ticket per cycle: policy name, **policy snapshot JSON** incl. working days, breaks and holiday dates, started at, response and resolution targets, elapsed / remaining / paused working minutes, state, completed at), **SLA Event** (append-only: Start, Pause, Resume, Recalculation, Extension, Breach, Completion, State Changed, Escalation; actor, reason, idempotency key unique). **HD Ticket fields:** `ss_sla_instance`, `ss_sla_state`, `ss_escalation_state`, `ss_assignment_cycle`, `ss_assignment_method`, `ss_assignment_status`. | §7.1, §8.1, §8.2, §8.5, §17.3 | Fixtures only module "Start Support"; a policy edit does not change an existing instance's targets (test). |
| 2.2 | SLA calculation service and states | `start_support/sla.py`: starts the instance when an SLA attaches; computes targets **from the snapshot** by building an unsaved HD Service Level Agreement from it and calling Helpdesk's `calc_time` / `calc_elapsed_time` (holidays served from the snapshot) [proposal; feasibility [assumed], first item of the spec]. Pause and resume on Paused-category statuses, each period recorded. States: Healthy → Warning (≥ Warning % of the active target) → At Risk (≥ At Risk %) → Breached (past the target); Paused while on hold; Completed when the target is met or the ticket is resolved or cancelled [proposal, D-P2-2]. A scheduler job (cron, every minute [proposal, D-P2-11]) updates open instances; every state change writes one SLA Event. Helpdesk's own `agreement_status` keeps running unchanged; a difference report lists tickets where they disagree. | §8.2–§8.4 | **AC-007** (pause excluded from working time) and the state tests in §Acceptance tests. |
| 2.3 | SLA audit and controlled changes | SLA Events for every engine action. Explicit **Extension** (Support Manager, reason required, new target and SLA Event) and **Recalculation** (only by explicit action after a policy change, reason required, SLA Event with old and new targets). SLA Event is append-only (no edit, no delete), like Ticket Event. | §8.2, §8.5, AC-015 | Every change of a target has one SLA Event with actor and reason; edits and deletes are refused. |
| 2.4 | 25% Team Leader escalation | **Routing cycle**: starts when a team is set on the ticket (stage Routed) and a Team Leader is known (`ss_lead_user`, filled from a new `HD Team.ss_team_leader` [proposal, D-P2-5]); ends with a **qualifying assignment action** (an assignment to an agent of the team other than the Team Leader [proposal, D-P2-3]), a team change (new cycle) or resolve / cancel. At cycle start the service stores `escalation_due_at` = start + 0.25 × T_allocated in **working minutes** (snapshot calendar). The scan (same cron job) picks cycles past `escalation_due_at`, then re-checks §9.2 inside a row lock: ticket eligible, cycle still current, no qualifying action, not resolved or cancelled, no escalation yet for this cycle (idempotency key `esc25:<cycle>`), no manual assignment since. Actions (§9.3): in-app notification to Team Leader and Customer Service, management per policy; Ticket Event "Escalated" and SLA Event "Escalation"; `ss_escalation_state` = Escalated; then auto-assignment (2.5) if the policy says so [D-P2-4]. | §9.1–§9.3 | **AC-004**: triggered **once** at the threshold (tests in §Acceptance tests). |
| 2.5 | Weighted-workload auto-assignment with race protection (and team routing) | **Eligibility** (§9.4): member of the ticket's team; active (`HD Agent.is_active`, User enabled); available (`HD Agent Status.category` = Active; never Unavailable); allowed to read the ticket (our `has_permission`); project membership [D-P2-7]; skills [D-P2-7]; workload under the maximum. **Score** (§9.5): sum of weights of the agent's open tickets and open Support Tasks (priority weight × status factor), divided by the agent's capacity; lowest wins; ties go to the agent assigned least recently (round robin as fallback). **Race protection** (§9.6): (1) unique **assignment-cycle id** per ticket cycle; (2) **atomic claim**: `UPDATE … SET claim = <token> WHERE name = <cycle> AND claim IS NULL` (affected rows = 1) or `SELECT … FOR UPDATE` on the cycle row, decided in the spec; (3) **idempotency key** `assign:<cycle>:<attempt>`, unique on Ticket Assignment; (4) **final eligibility check** inside the claim (ticket still open, still unassigned for this cycle, candidate still eligible and under the threshold); (5) the ToDo and the history row in the same transaction; (6) manual assignment takes the same claim, so a manual and an automatic assignment cannot both win. **Failure** (§9.7): no eligible agent → ticket stays unassigned, `ss_assignment_status` = Needs Review, notify the Support Manager, record the reason, retry per policy (max attempts and back-off [D-P2-8]). **Helpdesk team Assignment Rules are disabled** for teams that use the engine [D-P2-6], so Helpdesk's "never unassigned" fallback cannot fire. `ticket_events.add()` handles a duplicate-key insert as "already written" (gap above). **Team routing** (AC-003): category → `default_team`, then product → `default_team` (fields exist since 1.1) [D-P2-15]. | §9.4–§9.7, §17.4, AC-003 | **AC-005**: exactly one valid assignment operation (tests below); AC-003 if D-P2-15 = yes. |
| 2.6 | Assignment history | **Ticket Assignment** DocType (PRD §17.3 #5) [proposal]: ticket, cycle id, attempt, assignee, team, method (Manual, Auto-Weighted, Round Robin fallback, Escalation), actor, actor type, candidates and scores (JSON), result (Assigned, Failed, Superseded, Released), reason, started / ended, idempotency key (unique). Ticket Event "Assignment Changed" stays for the stepper and links to the row. Visible to agents in scope; never to customers. | §7.1, §9.6, §17.3 | Every assignment and every failed attempt has one row; a reassignment closes the previous row; customers cannot read it (permission test). |
| 2.7 | Tasks | **Recommendation: a Support Task DocType** [proposal, D-P2-9], with the §10 fields (ticket, project, assigned user and team, description, priority, estimated effort, start, due, status, completion notes) and the §10 lifecycle (Open, In Progress, Blocked, In Review, Completed, Cancelled). **Due date** = the ticket's resolution target minus a safety buffer (policy) [proposal], recomputed by the SLA service when the target moves. **Completion policy:** resolving a ticket with open required tasks is refused unless a Support Manager overrides with a reason [D-P2-10]; tasks are never auto-completed by the ticket. Permissions follow the parent ticket (reuse the 1.2 scope); customers never see tasks. Tasks feed the workload score (2.5). Duplicate task prevention: idempotency key per source action. | §10, §9.5, §9.6 | Task tests: lifecycle, due date from SLA, resolve blocked by an open task, scope, no duplicates on a retried action. |
| 2.8 | SLA Monitor screen | A `start_support` page in the agent area (like the 1.5 stepper route decision) [proposal, D-P2-12], themed with the design tokens: counters Healthy, At Risk (incl. Warning), Breached, Paused, Escalation Pending; table with ticket, priority, current owner, SLA deadline, remaining working time, SLA health, escalation state; filters (team, project, priority, state, owner) and a link to each ticket. Data from one whitelisted API that applies the HD Ticket permission scope; counts and rows from the same query. Remaining time comes from the backend; the page only counts down between refreshes. | §6.6, §8.4 | Ahmed reviews screenshots against the design canvas; a scope test shows an agent sees only tickets in scope; counts equal the table rows per filter. |
| 2.9 | Stepper markers and notifications | Extend `api.ticket_progress`: a stage is **Delayed** when its SLA target or stage target was passed, or the instance is At Risk or Breached [proposal]; an **escalation indicator** when `ss_escalation_state` is set, with the time and the recipients. Markers come only from SLA Events and Ticket Events (never stored labels). In-app notifications for Warning, At Risk, Breach and escalation, deduplicated per instance and state. Optional: an in-app notice to assignees when a customer replies on an Open-category ticket (gap found 2026-12-08, runbook, Email) [D-P2-16]. | §6.3, §9.3, §15 | Browser check: markers render on a delayed and an escalated ticket; no duplicate notification for the same state (AC-017 pattern). |
| 2.10 | Phase 2 verification | All tests above; the **concurrency suite** (below) with real parallel connections; a UAT script per role (Customer Service, Team Leader, Technical, Support Manager) covering: SLA start, pause and resume, Warning → At Risk → Breach, 25% escalation, auto-assignment, a failed assignment, tasks, the SLA Monitor. Report in `docs/phase-2-report.md`. | §22, §23 | Exit criterion met with evidence per check. |

## Acceptance tests

Each line becomes at least one automated test. Times use a test SLA policy with a fixed calendar (for example Sunday–Thursday 09:00–17:00, a 13:00–14:00 break, one holiday), and a frozen clock (`frappe.utils.now_datetime` patched) [proposal].

### SLA (2.1–2.3)

| ID | Scenario | Expected |
|---|---|---|
| S-1 | Ticket created on a working day at 16:30, response target 2 working hours | Target = next working day 10:30; SLA Event Start written once |
| S-2 | Created on Thursday 16:00 before a Sunday holiday | Target skips the weekend and the holiday |
| S-3 | Created during the break | Elapsed time starts at 14:00 |
| **AC-007a** | Ticket paused (status Replied) from 10:00 to 15:00 on a working day, then resumed | Elapsed working minutes exclude the pause (5 h, minus the 1 h break inside it = 4 h of working time not counted); resolution target moves by 4 working hours; SLA Events Pause and Resume, one each |
| **AC-007b** | Pause spanning a night and a holiday | Only working minutes inside the pause are excluded |
| **AC-007c** | Paused ticket reaches its old target time | State stays Paused, not Breached |
| S-4 | Elapsed reaches the Warning %, then the At Risk %, then the target | States Healthy → Warning → At Risk → Breached; one SLA Event per change; Breach written once |
| S-5 | Policy priority times changed after the instance started | Existing instance targets unchanged; only an explicit Recalculation (manager, reason) changes them, with an SLA Event holding old and new values |
| S-6 | Extension by a Support Manager; attempt by an agent | Manager: new target, SLA Event with reason; agent: refused |
| S-7 | Ticket resolved, then reopened | Instance Completed on resolve; reopen starts a new cycle/instance per D-P2-2, history kept (AC-018 pattern) |
| S-8 | SLA Event edit or delete via API | Refused |

### 25% escalation (2.4) — AC-004

| ID | Scenario | Expected |
|---|---|---|
| **AC-004a** | T_allocated = 120 working minutes; routed at 09:00, no action | Escalation at 09:30 working time (± one scan interval), **exactly one** Escalation event, notifications to Team Leader and Customer Service |
| AC-004b | Routed at 16:50 | 25% point counts working minutes only: next working day at 09:20 |
| AC-004c | Team Leader assigns a Technical agent at 09:20 | No escalation for this cycle |
| AC-004d | Team Leader assigns only themselves | Escalation still fires (if D-P2-3 confirms the TL does not count) |
| AC-004e | Ticket resolved or cancelled before 09:30 | No escalation |
| AC-004f | Team changed at 09:20 (new cycle) | First cycle never escalates; the new cycle has its own 25% point; at most one escalation per cycle |
| AC-004g | Manual assignment between the scan's selection and its action | Final check inside the lock sees it; no escalation |
| AC-004h | Scan run twice for the same due cycle (sequential) | One escalation (idempotency key) |

### Auto-assignment (2.5, 2.6) — AC-005, AC-003

| ID | Scenario | Expected |
|---|---|---|
| **AC-005a** | Three eligible agents with scores 3, 1, 2 | The agent with score 1 gets the ticket; one ToDo; one Ticket Assignment row with candidates and scores |
| AC-005b | Lowest-score agent is Unavailable, inactive, disabled, outside the project, or over the threshold | Skipped; reason in the candidates JSON |
| AC-005c | No eligible agent | Ticket stays unassigned; status Needs Review; Support Manager notified; reason recorded; retry per policy, not more |
| AC-005d | Tie | Least recently assigned wins |
| AC-005e | Same assignment request retried (same idempotency key) | No second ToDo, no second history row |
| AC-003 | Category with `default_team` | Ticket routed to that team; Routed stage and cycle start (if D-P2-15) |

### Concurrency (2.10) — PRD §23.4

Run with real parallel database connections (threads or processes, each with its own `frappe.connect`, started together by a barrier), on committed test data tagged "SS Test Data" and removed afterwards [proposal; harness feasibility [assumed], the first item of the 2.10 spec].

| ID | §23.4 item | Scenario | Expected |
|---|---|---|---|
| C-1 | Simultaneous manual and automatic assignment | Team Leader assigns agent A while the engine assigns the same cycle | Exactly one wins; the other gets a clear "already assigned" result; one open ToDo; history shows one Assigned and one Superseded/refused attempt |
| C-2 | Duplicate scheduler execution | Two workers run the escalation scan at the same moment on 20 due cycles | Exactly 20 escalations, no duplicates, no error in Error Log |
| C-3 | Duplicate scheduler execution | Two workers run auto-assignment for the same cycle | One assignment operation (AC-005) |
| C-4 | Concurrent customer replies | Two portal replies on the same Replied ticket at once | Both messages saved; one reopen transition; one Resume SLA Event; no deadlock left unhandled |
| C-5 | Repeated resolution events | Resolve sent twice in parallel | One Resolved Ticket Event, one SLA Completion |
| C-6 | Ticket Event duplicate key | Two writers with the same idempotency key | One row; neither caller fails |
| C-7 | Duplicate webhook delivery | — | **Out of scope for Phase 2** (no webhooks until Phase 4, AC-006). The shared idempotency helper used by C-6 is what Phase 4 will build on. |

### Other

| ID | Scenario | Expected |
|---|---|---|
| T-1 … T-5 | Task lifecycle; due date from the ticket's remaining SLA and buffer; resolve refused with an open required task; manager override with reason; customer cannot read tasks | As 2.7 |
| M-1, M-2 | SLA Monitor shows only tickets in scope; counter totals equal the filtered rows | As 2.8 |
| P-1, P-2 | Stepper Delayed marker on an At Risk ticket; escalation indicator after AC-004a | As 2.9 |
| AC-015 | Every SLA change, escalation and assignment has an actor and a time | SLA Event / Ticket Event / Ticket Assignment rows |

## Order and dependencies

2.0 (D5) → 2.1 → 2.2 → (2.3 and 2.4 in parallel; both need the instance) → 2.5 (needs 2.4 for the trigger and 2.6 for history; 2.6 is built with it) → 2.7 (needs 2.2 for due dates; feeds the 2.5 score, so the score's task part is switched on after 2.7) → (2.8 and 2.9 in parallel; need 2.2–2.5) → 2.10.

External dependencies: D5 approval and MariaDB root credentials (2.0); Ahmed's policy values (D-P2-2, -3, -8); an outgoing email account only if escalations must go by email (pre-launch item 9).

## Estimate

These are assumptions, not commitments. One developer working with Claude Code, plus Ahmed's reviews.

| Package | Effort (developer days) |
|---|---|
| 2.0 Separate bench | 1.5 – 3 |
| 2.1 SLA data model and policy | 2 – 3 |
| 2.2 SLA service and states | 4 – 7 |
| 2.3 SLA audit and controlled changes | 1.5 – 3 |
| 2.4 25% escalation | 3 – 5 |
| 2.5 Weighted assignment, race protection, team routing | 4 – 7 |
| 2.6 Assignment history | 1 – 2 |
| 2.7 Tasks | 3 – 5 |
| 2.8 SLA Monitor | 3 – 5 |
| 2.9 Stepper markers and notifications | 1.5 – 3 |
| 2.10 Verification incl. concurrency harness | 3 – 5 |
| **Total effort** | **27.5 – 48 days** |

- **Calendar time:** about 8–13 weeks, depending on spec review speed (each step needs Ahmed's OK), on the policy values (D-P2-2, -3, -8), and on off-hours build windows if D5 is not done. It isn't the effort total divided by five.
- **Biggest uncertainties:** (1) 2.2: reusing Helpdesk's calendar code against a snapshot (if it cannot be done cleanly, we write our own working-time calculator: +2–4 days); (2) 2.10: a reliable real-concurrency harness inside Frappe's test runner; (3) 2.8: how much of the monitor fits the Helpdesk agent shell versus a separate page (the same question as the 1.5 stepper).
- **Assumptions:** `start.erp` (on the new bench after 2.0) stays the test site; one SLA policy per project and priority is enough; Frappe's scheduler can run a job every minute on this machine [assumed; `scheduler_events` "cron" is supported in Frappe 16, checked in 2.2 spec]; no production data migration.

## Decisions needed before or during Phase 2

| # | Decision | Needed by | Default if no answer |
|---|---|---|---|
| D5 | Separate bench (spec 2.0: D5-a … D5-e) | Before 2.0 | Stay shared, build only off-hours |
| D-P2-1 | Policy home: extend HD Service Level Agreement, or a new SLA Policy DocType | 2.1 spec | **Extend HD SLA** (reuses calendar, holidays, UI) |
| D-P2-2 | State thresholds and which target drives the state; reopen = new instance or same instance | 2.1 spec | Warning at 50%, At Risk at 75% of the active target (response until first response, then resolution); reopen starts a new instance |
| D-P2-3 | T_allocated per priority, and what is a "qualifying assignment action" | 2.4 spec | Urgent 60, High 120, Medium 240, Low 480 working minutes; qualifying = assignment to a team agent other than the Team Leader |
| D-P2-4 | After the 25% trigger: escalate only, or escalate and auto-assign | 2.4 spec | Escalate and auto-assign |
| D-P2-5 | Where the Team Leader comes from | 2.1 spec | New `HD Team.ss_team_leader`, copied to `ss_lead_user` at routing |
| D-P2-6 | Turn off Helpdesk Assignment Rules for engine teams | 2.5 spec | Yes |
| D-P2-7 | Project membership and skills in eligibility | 2.5 spec | Project: ERPNext Project Users if present, else skip; skills: deferred (PRD gap recorded) |
| D-P2-8 | Weights, capacity, maximum workload, retry policy | 2.5 spec | Priority weight Urgent 8 / High 4 / Medium 2 / Low 1; capacity 1.0; max score 40; 3 retries, 15 min apart |
| D-P2-9 | Tasks: Support Task, or ERPNext Task linked to HD Ticket | 2.7 spec | **Support Task** (see below) |
| D-P2-10 | Completion policy when resolving with open tasks | 2.7 spec | Refuse; Support Manager override with reason |
| D-P2-11 | Scan frequency | 2.2 spec | Every minute |
| D-P2-12 | SLA Monitor location: `start_support` page or Desk report | 2.8 spec | `start_support` page |
| D-P2-13 | Management recipients for escalations | 2.4 spec | Support Manager role |
| D-P2-14 | Escalation by email | Before real use | In-app only until pre-launch item 9 is closed |
| D-P2-15 | Include team routing (AC-003) in Phase 2 | 2.5 spec | Yes (fields exist since 1.1) |
| D-P2-16 | In-app notice on a customer reply to an Open-category ticket | 2.9 spec | Yes |
| D6 | AGPL legal review (carried over) | Before any client use | Internal use only |

### D-P2-9: Support Task vs ERPNext Task (recommendation: Support Task)

| | Support Task (new DocType) [proposal] | ERPNext Task + `ss_hd_ticket` Custom Field |
|---|---|---|
| Lifecycle §10 | Exact (Open, In Progress, Blocked, In Review, Completed, Cancelled) | Different: Working, Pending Review, Overdue (set automatically), Template; no Blocked [verified in code] |
| Permissions | Follows the parent HD Ticket through the 1.2 scope code | Separate ERPNext Projects permissions; agents would need a Projects role, which also opens Projects, Timesheets and more [assumed; check in spec] |
| Due date from SLA | Our field, set by the SLA service | `exp_end_date`, but ERPNext's own validations and the Overdue job also act on it [assumed] |
| Workload score | Simple query | Query plus mapping of ERPNext statuses |
| Reuse (PRD §17.3 "avoid duplication") | Duplicates a task concept | Reuses Gantt, timesheets, project reports |
| Effort | 3–5 days (in the estimate) | Similar, plus status mapping and permission work |

Recommendation: **Support Task**, with an optional link to an ERPNext Task later for project accounting. The permission model and the §10 lifecycle decide it; reports that need ERPNext project data can join through `project`.

## First message for Claude Code (Phase 2, step 2.0 + 2.1 spec only)

```text
Phase 2 starts. Read docs/phase-2-plan.md, docs/specs/2.0-separate-bench.md, docs/phase-1-report.md,
docs/pre-launch-checklist.md and ~/start-support-docs/docs/PRD.md (§6.6, §7.1, §8, §9, §10, §17.3, §22, §23.4, §24).

Ground rules: work only in apps/start_support; never edit apps/helpdesk, apps/frappe or apps/erpnext; every command uses
--site start.erp; never touch ama.erp or jsd-test.localhost; build with --app start_support only; commit locally
after each approved step, never push.

Do now:
2.0 Separate bench: follow docs/specs/2.0-separate-bench.md phases A–C with the decisions I give (D5-a…e).
Stop before cutover (phase D) and report the untouched-proof record and the phase C results.

2.1 SLA data model: SPEC ONLY, no code. Write docs/specs/2.1-sla-data-model.md: ERD (mermaid); ss_ fields on
HD Service Level Agreement, HD Service Level Priority, HD Team and HD Ticket; SLA Instance, SLA Event and Ticket
Assignment DocTypes (fields, indexes, unique keys); the snapshot format; first, prove whether Helpdesk's
calc_time/calc_elapsed_time can run against an unsaved SLA built from a snapshot. Mark each item
"verified in code" / "assumed" / "proposal". Stop after the spec and wait for my approval.
```
