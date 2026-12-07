"""Ticket Event follows its ticket (Spec 1.2 §5): an event is readable only by
someone who can read the ticket. Customer roles have no Ticket Event permission at
all; permlevel 1 (technical_snapshot) has the same roles as on HD Ticket."""

import frappe

from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import permission_query as helpdesk_ticket_query
from start_support.permissions.hd_ticket import permission_query_conditions as ticket_scope_query
from start_support.permissions.roles import is_internal


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if user == "Administrator" or not doc.get("ticket"):
		return True
	return bool(frappe.has_permission("HD Ticket", "read", doc=doc.ticket, user=user))


def permission_query_conditions(user: str | None = None) -> str:
	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	if not is_internal(user):
		return "1 = 0"
	conditions = [c for c in (helpdesk_ticket_query(user), ticket_scope_query(user)) if c]
	if not conditions:
		return ""
	where = " AND ".join(f"({c})" for c in conditions)
	return f"`tabTicket Event`.ticket IN (SELECT name FROM `tabHD Ticket` WHERE {where})"
