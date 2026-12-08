# Upstream issues (Helpdesk / Frappe)

Issues found in upstream apps while building Start Support. We do not patch upstream apps
(ground rule); each entry says how it affects us.

| ID | Date | App / version | Issue | Evidence | Our impact | Status |
|---|---|---|---|---|---|---|
| U-1 | 2026-12-07 | Helpdesk 16.3.0 (`937f42f45`) | Portal new-ticket page (`/help/my-tickets/new`) logs `ReferenceError: pageActionLabel is not defined` | The shared header `studio/helpdesk/studio_components/header.json:171,175` evaluates `{{ pageActionLabel }}`; `customer_tickets.ts`, `ticket.ts` and `public_kb.ts` define it, `new_ticket.ts` does not. The `/help` page HTML loads no `start_support` asset (our `www/helpdesk` override only serves `/helpdesk`), and the error is the same with and without our changes (1.2 portal check, `block_endpoints` off and on). | Console error only; the header action is not shown on that page. The form works (ticket creation passed in the portal check). | Logged, not fixed (upstream). Report to Helpdesk. |
| U-2 | 2026-12-08 | Helpdesk 16.3.0 (`937f42f45`) | A customer's portal reply on an assigned ticket fails with HTTP 500 when no outgoing email account exists | `HDTicket.create_communication_via_contact` calls `send_reply_email_to_agent` first (when HD Settings "reply email to agent" is on and the ticket has assignees); that method catches the mail error and calls `frappe.throw(_(e))` with the exception object, so the response fails with "TypeError: Type is not JSON serializable: OutgoingEmailError" (UAT 1.6, step U6, ticket 0011). | The customer's reply is rolled back; customers cannot answer on assigned tickets until an outgoing account exists. Pre-launch item 9. | Logged, not fixed (upstream). Report to Helpdesk. |
