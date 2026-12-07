# ADR-001: Build Start Support as an extension app on Frappe Helpdesk v16

- **Status:** Accepted 2026-12-07; legal review of AGPL still open.
- **Date:** 2026-12-06
- **Evidence:** `docs/phase-0-environment-report.md` (Phase 0, 2026-12-06)
- **Supersedes:** the PRD's assumption of a standalone app on `ama.erp` (PRD v2.0, header, §17, §21).

## Context

The PRD (v2.0) describes Start Support as a new Frappe/ERPNext v16 application. On 2026-12-06 the product owner decided to build it on the existing Frappe Helpdesk app and to deploy it on `start.erp`, a test site, instead of `ama.erp`. Phase 0 tested that approach on the real bench:

- helpdesk moved from `version-15` to `version-16` (16.3.0) on Frappe 16.63.1. Migrate and build passed, and `/helpdesk` (agent UI) and `/help` (Studio customer portal) render.
- A separate app `start_support` (`required_apps = ["helpdesk"]`) installs on `start.erp` only. The PoC passed end to end:
  - a Custom Field on HD Ticket, exported as a fixture;
  - a `validate` doc_event, tested on real saves;
  - brand tokens applied to the agent UI through a `www/helpdesk` override, with no edit to helpdesk source;
  - dark theme by default, and lime limited to focus, the active nav item and selected states.
- Gap analysis (report §4): Helpdesk already covers the ticket core, server-side SLA working-time calculation, assignment rules, internal comments and mentions, email, the knowledge base and basic reports. It lacks the PRD's distinctive parts: the 25% escalation engine, SLA instances and audit, tasks, tenant/project/product data, the SaaS widget, WhatsApp, integration reliability, a state machine with role gates, and KB review and auto-drafts.

## Decision

1. **Platform.** Start Support = Frappe Helpdesk `version-16` plus our app `start_support`. HD Ticket is the ticket record.
2. **No forks.** No file under `apps/helpdesk` is edited. Helpdesk updates come only from upstream `version-16`. Where Helpdesk already overrides a class (Email Account, Assignment Rule, User Invitation), we subclass its class.
3. **Reuse first (PRD §17.3).** Reuse HD Ticket, HD Team, HD Agent, HD Service Level Agreement, HD Article, Contact, Customer, User, and ERPNext Project and Task where their lifecycle and permissions fit. Create new DocTypes only for missing entities.
4. **Extension mechanisms:**
   - Custom Fields and Property Setters with the prefix `ss_`, module "Start Support", exported as fixtures filtered by module;
   - `doc_events` and services for behaviour;
   - `scheduler_events` for SLA thresholds and the 25% rule;
   - permission hooks only to narrow Helpdesk's rules.
5. **Frontend:**
   - the Helpdesk agent UI is re-themed through the `www/helpdesk` override and the token bridge stylesheet;
   - small in-screen changes use HD Form Script and HD Field Layout, shipped as fixtures;
   - screens Helpdesk doesn't have (SLA Monitor, escalations, workload) are `start_support` pages on their own routes, using frappe-ui and the Start Support design system;
   - the customer portal is Helpdesk's `/help` (Studio app), themed in a later phase.
6. **Environment.** Development and testing happen on `start.erp` only. `ama.erp` (live JSD site) and `jsd-test.localhost` are never changed. Every Start Support command uses `--site start.erp`.
7. **Licence.** `start_support` is marked AGPL-3.0, matching Helpdesk, pending legal review (see Open items).

## Consequences

**Positive**
- Most of PRD §6–§8 and §12–§16 already exists. Phase 1 starts from a working ticket system, not from zero.
- Helpdesk security fixes and features keep arriving through upstream updates.

**Negative / risks** (report §6)
- **R1. Shared bench.** `start.erp` shares a bench with the live `ama.erp`. A build on 2026-12-06 stopped all bench services for about 40 minutes. Production needs its own bench (PRD §21.2).
- **R3. Upstream lock file.** Helpdesk v16's `desk/yarn.lock` is missing entries and gets rewritten on install. Restore it after installs.
- **R4. Coupling to Helpdesk internals.** The theme override depends on Helpdesk's template path, `get_context` and some frappe-ui class names. An automated render-and-colour check must run after every helpdesk or frappe update.
- **R6. Licence.** AGPL-3.0 may oblige us to make the source available to customers we serve over a network. This needs legal review before Start Support is offered to clients.
- **R7. Tenant field.** The field is read-only in the UI, but that doesn't block API writes. It must be server-derived (PRD §19.2) and is handled in Phase 1.
- Some PRD screens become Helpdesk screens with changes rather than the exact designs. The design canvas stays the target, and differences are recorded per screen.

## Alternatives considered

- **Standalone app (the PRD as written).** Rejected: it rebuilds what Helpdesk already provides, adding time and maintenance.
- **Fork Helpdesk.** Rejected: upstream updates would become merges, and the AGPL exposure is larger.
- **Restricted MVP with Client/Server Scripts (PRD §21.1 fallback).** Not needed: custom app deployment is proven.

## Open items for the decision-maker

1. Legal review of AGPL-3.0 for the planned commercial use.
2. Git remote for `start_support` (currently a local repository only, a single copy).
3. When to move `start.erp` (or production) to its own bench, separate from `ama.erp`.
4. Update the PRD: deployment target `start.erp`, platform Helpdesk v16.
