# Start Support — Phase 1 plan (Core Foundation on Helpdesk v16)

- **Status:** Proposed, 2026-12-06. Based on ADR-001 and the Phase 0 report.
- **PRD Phase 1 deliverables (§22):** data model, role and permission matrix, ticket state machine, basic support workspace, customer and project mapping, ticket CRUD.
- **Exit criterion (PRD §22):** a complete basic ticket lifecycle works securely, on `start.erp`, proven by automated tests.
- **Out of scope for Phase 1:** SLA instances and the 25% rule (Phase 2), the portal theme and the widget (Phase 3), WhatsApp (Phase 4), the KB workflow (Phase 6).

## Ground rules for every step (give these to Claude Code)

- Work only in `apps/start_support`. Never edit `apps/helpdesk` or `apps/frappe`.
- Run every command with `--site start.erp`. Never touch `ama.erp` or `jsd-test.localhost`.
- Do the design before the code (PRD §29): each step starts with a short spec in `docs/`, which Ahmed approves before coding.
  - **Spec location (decided 2026-12-07, Ahmed):** step specs live in `apps/start_support/docs/specs/` (e.g. `docs/specs/1.1-data-model.md`), so they are version-controlled with the app. ADR-001 and this plan moved to `apps/start_support/docs/` on 2026-12-07 (pointer files remain in `~/frappe-bench/docs/`).
- Prefer one targeted build: `bench build --app start_support`. Avoid `bench new-app` and full builds while ama.erp users are active, because of the outage risk (R1).
- Every business rule gets a test (`bench --site start.erp run-tests --app start_support`).
- Commit locally after each approved step, and never push without a remote and approval.

## Work packages

| # | Package | What gets built | PRD | Acceptance |
|---|---|---|---|---|
| 1.0 | Setup | Copy the design handoff to `apps/start_support/design/`. Add `apps/start_support/CLAUDE.md` with the ground rules plus "UI work follows design/CLAUDE.md". Add a test skeleton. Add the theme regression check (render `/helpdesk`, assert the token links; headless colour check). | §29, R4 | Tests run green; the theme check passes. |
| 1.1 | Data model spec, then build | **Spec first:** `docs/specs/1.1-data-model.md` with an ERD, every `ss_` field on HD Ticket with type and source, the new DocTypes, and what is reused (Project, Customer, Contact). **Then build:** Custom Fields (project, product, source_channel, category, subcategory, impact, urgency, stepper_stage, lifecycle timestamps, lead_user, user_resolution, technical_resolution, root_cause); DocTypes **Support Tenant** (tenant ↔ customer ↔ verified source), **Support Product** (or reuse Item, decided in the spec) and **Ticket Event**. | §7.1, §17.3, §17.4 | AC-001: a valid ticket is created and linked. Fixtures export only module "Start Support". |
| 1.2 | Roles and permissions | **Spec:** `docs/specs/1.2-permission-matrix.md`, mapping PRD roles (§3) to Frappe roles, HD Agent and HD Team. **Build:** roles; `permission_query_conditions` and `has_permission` on HD Ticket and the new DocTypes; customer tenant isolation; technical-resolution field restricted; Desk access restricted for customers. | §3, §19 | AC-002 (tenant isolation), AC-008 (internal content not exposed), AC-009 (technical resolution restricted), AC-013 (attachments follow parent), AC-014 (Desk restriction). All as automated tests. |
| 1.3 | State machine | **Spec:** `docs/specs/1.3-state-transitions.md`, a transition matrix (from → to, roles, required fields, events) mapped onto HD Ticket Status and its categories. **Build:** a transition service enforced in `validate`; every transition writes a Ticket Event; `stepper_stage` is derived from events, never edited directly; the reopen policy records reason and requester and keeps the old resolution. | §7.2, §7.3, §6.3 | AC-015 (critical actions traceable), AC-018 (reopen keeps the history). Invalid transitions are rejected by API and UI. |
| 1.4 | Customer, tenant and project mapping | Customer ↔ Projects ↔ Products ↔ Tenants. Tenant is **set only on the server** from the contact or customer mapping or a verified integration; an API write of `ss_tenant_id` is rejected (fixes R7). Project defaults on new tickets. | §7.1, §11.2, §19.2 | A test proves the client cannot set the tenant; a project default is applied. |
| 1.5 | Basic workspace (agent UI) | Theme pass: brand logo and name through HD Settings, Inter and Space Grotesk loaded, the remaining Helpdesk colours mapped (R5). New fields placed through HD Field Layout. A ticket-progress stepper (read-only, from Ticket Events): try an HD Form Script first, and if that can't render it cleanly, show it on a `start_support` ticket-detail route. Record the result as a decision. | §6.2, §6.3, §5 | Ahmed reviews screenshots against the design canvas (Ticket Workspace and Inbox). Differences are listed. |
| 1.6 | Phase 1 verification | All of the tests above, plus a manual UAT script for one full lifecycle: create → triage → assign → in progress → resolve → reopen → close, as agent, team leader and customer. A report in `docs/phase-1-report.md`. | §22, §23 | Exit criterion met; the report has evidence for each check. |

## Order and dependencies

1.0 → 1.1 → (1.2 and 1.3 in parallel; both need the 1.1 fields) → 1.4 (needs 1.1 and 1.2) → 1.5 (needs 1.1 and 1.3 for the stepper) → 1.6.

## Estimate

These are assumptions, not commitments. One developer working with Claude Code, plus Ahmed's reviews.

| Package | Effort (developer days) |
|---|---|
| 1.0 Setup | 0.5 – 1 |
| 1.1 Data model | 2 – 4 |
| 1.2 Permissions | 3 – 5 |
| 1.3 State machine | 3 – 5 |
| 1.4 Mapping and tenant | 2 – 3 |
| 1.5 Workspace UI | 3 – 6 |
| 1.6 Verification | 1.5 – 3 |
| **Total effort** | **15 – 27 days** |

- **Calendar time:** about 4–7 weeks, depending on how fast specs are reviewed (each spec needs Ahmed's OK) and on the open decisions below. It isn't the effort total divided by five.
- **Biggest uncertainty:** 1.5. How far Helpdesk's agent UI can be bent without a fork decides whether the stepper and extra panels live inside Helpdesk or on our own pages.
- **Assumptions:** start.erp stays available as the test site; no production data migration in Phase 1; ERPNext Project is reused for projects.

## Decisions needed before or during Phase 1

| # | Decision | Needed by | Default if no answer |
|---|---|---|---|
| D1 | ADR-001 approval | Before 1.0 | — (blocking) |
| D2 | Product entity: reuse ERPNext Item, or a new Support Product DocType | 1.1 spec | New **Support Product** (simpler permissions) |
| D3 | Do customers and Sales see tickets by tenant, project or customer? | 1.2 spec | By customer (+ tenant) |
| D4 | Git remote for `start_support` | Before the first push | Stay local; keep regular backups of the repo |
| D5 | Separate bench for Start Support (risk R1) | Before Phase 2 | Stay shared; build only off-hours |
| D6 | AGPL legal review | Before any client use | Internal use only |

## First message for Claude Code (Phase 1, step 1.0 + 1.1 spec only)

```text
Phase 1 starts. Read docs/phase-0-environment-report.md, then ~/start-support-docs/docs/PRD.md
(§3, §7, §17, §19, §22, §29), then docs/ADR-001-build-on-frappe-helpdesk.md and docs/phase-1-plan.md.

Ground rules: work only in apps/start_support; never edit apps/helpdesk or apps/frappe; every command uses
--site start.erp; never touch ama.erp or jsd-test.localhost; build with --app start_support only;
commit locally after each approved step, never push.

Do now:
1.0 Setup
- Copy ~/start-support-docs/design into apps/start_support/design/.
- Create apps/start_support/CLAUDE.md with the ground rules above + "UI work follows design/CLAUDE.md".
- Add a test skeleton and a test that renders /helpdesk on start.erp and asserts tokens.css and helpdesk-theme.css are linked.
- Run the tests; commit.

1.1 Data model — SPEC ONLY, no code:
- Write docs/specs/1.1-data-model.md: ERD (mermaid), every ss_ custom field on HD Ticket (name, type, options/link,
  who sets it, read-only or not), new DocTypes (Support Tenant, Ticket Event, and Support Product vs reusing Item:
  give pros/cons and recommend), what is reused (Project, Customer, Contact, HD Team, HD Agent), and the fixtures plan.
- Mark each item "verified in code" or "assumed".
Stop after the spec and wait for my approval before writing any DocType or field.
```
