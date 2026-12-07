# Screen inventory

Live canvas: https://claude.ai/artifact/9aZSMqsL5VoAr5u4tY9eMu (open a screen with `#artboard-<File>`, e.g. `#artboard-Main`).
Design system: https://claude.ai/artifact/KXokUaAGQesbF5KFcFr2bP

All data in the screens is fictional sample data. Status of every screen: **design v1, proposed, not yet approved.**

| # | File | Screen | PRD | What to build from it | Data it needs (from PRD §7, §11, §14) |
|---|---|---|---|---|---|
| 1 | Main.dc.html | Ticket Workspace | §6.3, §12 | Header with actions, derived stepper, unified timeline (customer / agent / internal / system events), composer with Public reply ↔ Internal note, right panel with Details ↔ Internal chat | Support Ticket, Ticket Message (visibility), Ticket Event, Ticket Internal Chat Message, SLA Instance, Ticket Assignment, linked Tasks, KB suggestions |
| 2 | Inbox.dc.html | Ticket Inbox | §6.2 | Saved views, search, filter chips, sort, bulk bar, paginated rows, preview panel with quick actions | Ticket list API with filters, paging, SLA state, unread flag |
| 3 | Dashboard.dc.html | Executive Dashboard | §6.1, §16 | 6 KPI tiles, volume trend, SLA compliance bar, priority/project/channel/workload bars, escalations and team tables, pending and recent lists, filter row | Aggregates scoped to the viewer's permissions |
| 4 | SlaMonitor.dc.html | SLA Monitor | §6.6, §8 | State cards that act as filters (incl. Escalation pending), table with remaining working time | SLA Instance + escalation_state |
| 5 | Portal.dc.html | Customer Portal (Arabic, RTL, light) | §2.2 B | Hero with search, request list with simplified progress, needs-reply state, resolution confirmation and reopen, CSAT | Customer-scoped ticket API (no internal fields) |
| 6 | CreateTicket.dc.html | Create Ticket modal | §6.4 | Customer → contact filtering, project default, duplicate warning, priority with SLA hint, attachments, draft | Customer, Contact, Project, duplicate check endpoint |
| 7 | AssignModal.dc.html | Assignment modal | §6.5, §9 | Team and TL, eligible members with workload score and availability, reason, task deadline with safety buffer | Eligibility service, workload scores (no other employee data) |
| 8 | KnowledgeBase.dc.html | Knowledge Base review | §6.8, §14 | Review queue, auto-drafted article from a ticket, lifecycle, restricted internal technical notes, approve / request changes | Knowledge Base Article (+ source_ticket, internal notes) |
| 9 | Notifications.dc.html | Notification Center | §6.9, §15 | Drawer, type tabs, unread state, mark all read, deep links, mandatory-alert note | Notification log per user + preferences |
| 10 | Widget.dc.html | SaaS support widget | §2.2 C, §11.2 | Launcher and panel inside a host app, auto-captured context (verified server-side), my requests | Widget submission API (signed, tenant verified) |
| 11 | SlaPolicy.dc.html | SLA policy settings | §6.10, §8–9 | Policy scope and calendar, targets per priority, thresholds, 25% rule, auto-assign options, pause conditions, versioning note | SLA Policy (versioned), Working Schedule, Holiday Calendar |
| — | AppHeader.dc.html | Global header | §4.2 | Shared component | SLA health, escalation count, channel status, notifications |
| — | AppSidebar.dc.html | Sidebar | §4.1 | Shared component, `active` prop | Permission-filtered nav + counts |

## Not designed yet
- Customer portal ticket detail and the new-request form (the widget form covers the fields).
- Team Workload, Customers and Projects pages; Reports beyond the dashboard; Users & Teams, Routing Rules, Integrations and Audit Log settings.
- Internal screens in Arabic RTL (the tokens and components support it; only the portal was drawn in RTL).
- Empty, error and loading states per screen (rules exist in CLAUDE.md, mockups don't).
