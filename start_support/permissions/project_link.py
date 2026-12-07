"""Project picker for the ticket's `ss_project` field (decision 2026-12-07, 1.3 acceptance item 8).

Agents have no ERPNext Project permission, and they do not get one. The link search
(`frappe.desk.search.search_link`, which both the Helpdesk agent screen and the desk
form call) is wrapped: when a user who cannot read Project searches Projects, they get
only the **name and title** of the **active** projects (status Open, Is Active = Yes) of
the **ticket's customer**, and only for a ticket they can read.

The agent screen sends no ticket in the search request (Link.vue posts doctype, txt,
filters and page_length only), so the ticket comes from the page the request was made on
(`Referer`: /helpdesk/tickets/<name> or /app/hd-ticket/<name>). Without a readable ticket,
nothing is returned. Users with Project read permission get Frappe's normal search.
"""

import re
from urllib.parse import unquote, urlparse

import frappe

from helpdesk.utils import is_agent
from start_support.start_support.doctype.support_tenant.support_tenant import get_erpnext_customer

CMD = "frappe.desk.search.search_link"
MINE = "start_support.permissions.project_link.search_link"
TICKET_PAGES = (
	re.compile(r"^/helpdesk/tickets/([^/?#]+)"),
	re.compile(r"^/app/hd-ticket/([^/?#]+)"),
)


@frappe.whitelist()
def search_link(doctype: str, txt: str = "", *args, **kwargs):
	if doctype != "Project" or frappe.has_permission("Project", "read") or not is_agent():
		return frappe.call(_previous(), doctype, txt, *args, **kwargs)
	return ticket_projects(ticket_from_referer(), txt, page_length=kwargs.get("page_length") or 10)


def ticket_projects(ticket: str | None, txt: str = "", page_length: int = 10) -> list[dict]:
	"""Active projects of the ticket's customer: `value` (name) and `description` (title) only."""
	if not ticket or not frappe.db.exists("HD Ticket", ticket):
		return []
	if not frappe.has_permission("HD Ticket", "read", doc=ticket):
		return []
	hd_customer = frappe.db.get_value("HD Ticket", ticket, "customer")
	erpnext_customer = get_erpnext_customer(hd_customer) if hd_customer else None
	if not erpnext_customer:
		return []
	filters = {"customer": erpnext_customer, "status": "Open", "is_active": "Yes"}
	or_filters = None
	if txt:
		or_filters = {"name": ["like", f"%{txt}%"], "project_name": ["like", f"%{txt}%"]}
	rows = frappe.get_all(
		"Project",
		filters=filters,
		or_filters=or_filters,
		fields=["name", "project_name"],
		order_by="project_name asc",
		limit=min(int(page_length or 10), 50),
	)
	return [{"value": r.name, "description": r.project_name} for r in rows]


def ticket_from_referer() -> str | None:
	request = getattr(frappe.local, "request", None)
	referer = request.headers.get("Referer") if request else None
	if not referer:
		return None
	path = unquote(urlparse(referer).path)
	for pattern in TICKET_PAGES:
		match = pattern.match(path)
		if match and match.group(1) != "new":
			return match.group(1)
	return None


def _previous():
	hooks = frappe.get_hooks("override_whitelisted_methods", {}).get(CMD, [])
	index = hooks.index(MINE) if MINE in hooks else len(hooks)
	return frappe.get_attr(hooks[index - 1] if index > 0 else CMD)
