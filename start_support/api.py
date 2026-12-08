"""Read-only APIs for the agent workspace (Spec 1.5, approved 2026-12-08).

- `ticket_progress`: the stepper's data (§6, decision U4). Derived from Ticket Events,
  never stored by the client.
- `customer_projects`: the project choices on the new-ticket page (§7, decision U5).
"""

import frappe
from frappe import _

from helpdesk.utils import is_agent
from start_support import lifecycle
from start_support.permissions.roles import scoped_roles
from start_support.start_support.doctype.support_tenant.support_tenant import get_erpnext_customer

# The stepper shows "Review" for the stored stage "Pending / Review" (Spec 1.5 §6).
STAGE_LABELS = {"Pending / Review": "Review"}


@frappe.whitelist(methods=["GET"])
def ticket_progress(ticket: str) -> dict:
	"""The ticket's stepper: the 8 stages, the current one, the ones completed or skipped, when each
	was reached in the current cycle, and how often the ticket was reopened.
	Needs read permission on the ticket. Returns no event data or technical snapshot."""
	if not frappe.db.exists(lifecycle.TICKET, ticket):
		raise frappe.DoesNotExistError(_("Ticket {0} not found").format(ticket))
	doc = frappe.get_doc(lifecycle.TICKET, ticket)
	doc.check_permission("read")

	events = frappe.get_all(
		"Ticket Event",
		filters={"ticket": ticket},
		fields=["event_type", "from_value", "to_value", "stage", "occurred_at", "data"],
		order_by="occurred_at asc, creation asc, name asc",
	)
	current = lifecycle.derive_stage(events, lifecycle._ticket_state(doc))
	index = lifecycle.STAGES.index(current) if current in lifecycle.STAGES else -1

	start = max(
		(i for i, e in enumerate(events) if e.event_type in ("Created", "Reopened")), default=0
	)
	reached = {}
	for e in events[start:]:
		if e.stage and e.stage not in reached:
			reached[e.stage] = e.occurred_at
	# "Skipped" needs the ticket's full history: tickets whose Created event was
	# backfilled (before 1.3) have no stage records, so their past stages show as done.
	created = next((e for e in events if e.event_type == "Created"), None)
	full_history = bool(created) and not frappe.parse_json(created.data or "{}").get("backfilled")
	ever = (_reached_stages(events) | {"Received"}) if full_history else set(lifecycle.STAGES)

	stages = []
	for i, stage in enumerate(lifecycle.STAGES):
		label = STAGE_LABELS.get(stage, stage)
		if stage == "Closed" and doc.status == lifecycle.CANCELLED:
			label = "Cancelled"
		stages.append(
			{
				"stage": stage,
				"label": _(label),
				"state": _state(i, index, stage in ever),
				"reached_at": reached.get(stage) if i <= index else None,
			}
		)
	return {
		"ticket": doc.name,
		"current": current,
		"stages": stages,
		"reopened_count": sum(1 for e in events if e.event_type == "Reopened"),
	}


def _reached_stages(events) -> set:
	"""Stages the ticket ever reached: each event's stored stage, plus the stage a status
	change itself stands for. A ticket routed and auto-assigned before it is set to Triaged
	stores that status change at stage "Assigned", yet it was triaged (UAT 1.6, ticket 0011)."""
	reached = {e.stage for e in events if e.stage}
	for e in events:
		if e.event_type == "Status Changed":
			if e.to_value == lifecycle.TRIAGED:
				reached.add("Triaged")
			elif e.to_value in lifecycle.STATUS_STAGE:
				reached.add(lifecycle.STATUS_STAGE[e.to_value])
	return reached


def _state(i: int, index: int, ever_reached: bool) -> str:
	"""Before the current stage: "done" if the ticket's events ever reached it, else
	"skipped" (shown dimmed; 1.5 acceptance, optional fix)."""
	if i < index:
		return "done" if ever_reached else "skipped"
	return "current" if i == index else "upcoming"


@frappe.whitelist(methods=["GET", "POST"])  # frappe-ui `call` in form scripts posts; read-only
def customer_projects(customer: str | None = None) -> list[str]:
	"""Names of the active projects of an HD Customer, for an agent creating a ticket.
	Unrestricted agents get any customer's; scoped roles only a customer they already
	have a ticket in scope for (decision U5). Everyone else gets nothing."""
	if not customer or not is_agent():
		return []
	if not customer_allowed(customer):
		return []
	from start_support.mapping import active_projects

	return active_projects(get_erpnext_customer(customer))


def customer_allowed(hd_customer: str, user: str | None = None) -> bool:
	"""Decision U5: may this agent pick projects of this customer on a new ticket?"""
	user = user or frappe.session.user
	if not hd_customer or not frappe.db.exists("HD Customer", hd_customer):
		return False
	if user == "Administrator" or not scoped_roles(user):
		return True
	# Scoped: only customers with at least one ticket the user may read (1.2 scope rules
	# apply through permission_query_conditions).
	return bool(
		frappe.get_list(lifecycle.TICKET, filters={"customer": hd_customer}, limit=1, pluck="name")
	)
