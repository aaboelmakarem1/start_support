# Pre-launch checklist (Start Support)

Items that must be closed or explicitly accepted before go-live. Each links to the record
that raised it. Status as of 2026-12-08 (Phase 1 report).

## Open items

| # | Item | Source | Owner | Status |
|---|---|---|---|---|
| 1 | **Search API leak test.** Prove that Helpdesk's search (`helpdesk.api.search.search`) never returns internal comments, permlevel-1 text or other customers' tickets to a customer. Not testable on the current bench (see environment gap E-1). | Spec 1.2 §15.4; E-1 | Dev | Open |
| 2 | R7: customer CC addresses stay visible to other users of the same ticket | Spec 1.2 §14, decision P7 | Ahmed | Accepted for now; review |
| 3 | R3: Helpdesk dashboards and stats count across all tickets for any agent | Spec 1.2 §14 | Ahmed | Open (Phase 6 reporting) |
| 4 | R4: an internal comment's upload sits on the ticket until the comment is posted | Spec 1.2 §10, §14 | Dev | Open |
| 5 | Non-allowlisted endpoints are not wrapped (e.g. `frappe.desk.reportview.get_count`); `block_endpoints` must stay on in production | Spec 1.2 §15.5 | Ops | Open |
| 6 | Data retention and anonymisation policy for tickets and events (S7) | Spec 1.1 amendment 3 | Ahmed | Open |
| 7 | AGPL legal review of building on Helpdesk | ADR-001 | Ahmed | Open |
| 8 | Brand: approve the lockup, or set HD Settings `brand_name`, `brand_logo`, `favicon` to client values, before any client uses the portal | Spec 1.5 G4; runbook | Ahmed | Open |
| 9 | **Outgoing email account** configured and tested on the target site: an agent's email reply works (E-2) and a customer's portal reply on an assigned ticket succeeds (upstream U-2). Re-run UAT steps U5 and U6 with delivery to test addresses. **Update 2026-12-08:** on `start.erp`, HD Settings `enable_reply_email_to_agent` is now 0 (runbook, Email), so the portal-reply failure (R-E2b / U-2) no longer occurs there (checked on ticket 0009, rolled back). Agent email replies (R-E2) still need the account. | Phase 1 report R-E2, R-E2b | Ops | Open (blocks real use; R-E2b mitigated on `start.erp`) |
| 11 | **Agent reply-notice email stays off** on the target site: HD Settings `enable_reply_email_to_agent` = 0 (a DB setting, not a fixture; a new or restored site gets Helpdesk's default 1). Decide with Ahmed whether to re-enable it once the outgoing account works. | Runbook, Email (2026-12-08) | Ops / Ahmed | Open (set on `start.erp` 2026-12-08) |
| 10 | On any site cloned from `start.erp`: team Billing and its round-robin rule contain the test user `ss.tl.test@example.com` (added for the UAT) | Phase 1 report §4 | Ops | Open |

## Environment gaps

| ID | Gap | Effect | Tied to | Action |
|---|---|---|---|---|
| E-1 | Redis on this bench has no RediSearch module (`FT.CREATE` fails in `helpdesk.search.build_index`) | Helpdesk search cannot be built or tested here | Decision D5 (separate bench; `phase-1-plan.md`). The bench is shared with the live `ama.erp` site, so Redis is not changed. | Run checklist item 1 on the separate Start Support bench (or staging) with a Redis that has RediSearch |
| E-2 | No outgoing email account on `start.erp` (and no `mail_server` in its config) | Agent email replies are refused; customer portal replies on assigned tickets fail (U-2) | Item 9 | Configure an account on the target site; on test sites mute per site only |
