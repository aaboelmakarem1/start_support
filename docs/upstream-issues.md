# Upstream issues (Helpdesk / Frappe)

Issues found in upstream apps while building Start Support. We do not patch upstream apps
(ground rule); each entry says how it affects us.

| ID | Date | App / version | Issue | Evidence | Our impact | Status |
|---|---|---|---|---|---|---|
| U-1 | 2026-12-07 | Helpdesk 16.3.0 (`937f42f45`) | Portal new-ticket page (`/help/my-tickets/new`) logs `ReferenceError: pageActionLabel is not defined` | The shared header `studio/helpdesk/studio_components/header.json:171,175` evaluates `{{ pageActionLabel }}`; `customer_tickets.ts`, `ticket.ts` and `public_kb.ts` define it, `new_ticket.ts` does not. The `/help` page HTML loads no `start_support` asset (our `www/helpdesk` override only serves `/helpdesk`), and the error is the same with and without our changes (1.2 portal check, `block_endpoints` off and on). | Console error only; the header action is not shown on that page. The form works (ticket creation passed in the portal check). | Logged, not fixed (upstream). Report to Helpdesk. |
