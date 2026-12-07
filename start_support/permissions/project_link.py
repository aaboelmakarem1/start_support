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

New-ticket page (Spec 1.5 §7, decision U5): there is no ticket yet. The "Project by
customer" form script asks `start_support.api.customer_projects` for the chosen
customer's project names and narrows the field with Helpdesk's `applyFilters`, which
sends `filters = {"name": ["in", [...]]}`. Those names are checked again here: only
active projects of a customer the agent may pick (`api.customer_allowed`) are returned.
"""

import json
import re
from urllib.parse import unquote, urlparse

import frappe

from helpdesk.utils import is_agent
from start_support.start_support.doctype.support_tenant.support_tenant import get_erpnext_customer

CMD = "frappe.desk.search.search_link"
MINE = "start_support.permissions.project_link.search_link"
NEW_TICKET_PAGES = (re.compile(r"^/helpdesk/tickets/new/?$"),)
TICKET_PAGES = (
	re.compile(r"^/helpdesk/tickets/([^/?#]+)"),
	re.compile(r"^/app/hd-ticket/([^/?#]+)"),
)


@frappe.whitelist()
def search_link(doctype: str, txt: str = "", *args, **kwargs):
	if doctype != "Project" or frappe.has_permission("Project", "read") or not is_agent():
		return frappe.call(_previous(), doctype, txt, *args, **kwargs)
	page_length = kwargs.get("page_length") or 10
	ticket = ticket_from_referer()
	if not ticket and referer_path_matches(NEW_TICKET_PAGES):
		return new_ticket_projects(named_in(kwargs.get("filters")), txt, page_length=page_length)
	return ticket_projects(ticket, txt, page_length=page_length)


def new_ticket_projects(names: list[str], txt: str = "", page_length: int = 10) -> list[dict]:
	"""The named projects that are active and belong to a customer the agent may pick."""
	from start_support.api import customer_allowed

	if not names:
		return []
	or_filters = {"name": ["like", f"%{txt}%"], "project_name": ["like", f"%{txt}%"]} if txt else None
	rows = frappe.get_all(
		"Project",
		filters={"name": ["in", names[:200]], "status": "Open", "is_active": "Yes"},
		or_filters=or_filters,
		fields=["name", "project_name", "customer"],
		order_by="project_name asc",
		limit=min(int(page_length or 10), 50),
	)
	allowed = {}
	out = []
	for r in rows:
		if r.customer not in allowed:
			hd_customer = frappe.db.get_value("HD Customer", {"erpnext_customer": r.customer})
			allowed[r.customer] = bool(hd_customer) and customer_allowed(hd_customer)
		if allowed[r.customer]:
			out.append({"value": r.name, "description": r.project_name})
	return out


def named_in(filters) -> list[str]:
	"""Names from `{"name": ["in", [...]]}` or `[["Project", "name", "in", [...]]]`."""
	if isinstance(filters, str):
		try:
			filters = json.loads(filters)
		except ValueError:
			return []
	conditions = []
	if isinstance(filters, dict):
		value = filters.get("name")
		if isinstance(value, list | tuple) and len(value) == 2:
			conditions.append(("name", value[0], value[1]))
	elif isinstance(filters, list | tuple):
		for c in filters:
			if isinstance(c, list | tuple) and len(c) in (3, 4):
				conditions.append(tuple(c[-3:]))
	for fieldname, operator, value in conditions:
		if fieldname == "name" and str(operator).lower() == "in":
			if isinstance(value, str):
				value = [v.strip() for v in value.split(",") if v.strip()]
			return [str(v) for v in value or []]
	return []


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


def referer_path() -> str | None:
	request = getattr(frappe.local, "request", None)
	referer = request.headers.get("Referer") if request else None
	return unquote(urlparse(referer).path) if referer else None


def referer_path_matches(patterns) -> bool:
	path = referer_path()
	return bool(path) and any(p.match(path) for p in patterns)


def ticket_from_referer() -> str | None:
	path = referer_path()
	if not path:
		return None
	for pattern in TICKET_PAGES:
		match = pattern.match(path)
		if match and match.group(1) != "new":
			return match.group(1)
	return None


def _previous():
	hooks = frappe.get_hooks("override_whitelisted_methods", {}).get(CMD, [])
	index = hooks.index(MINE) if MINE in hooks else len(hooks)
	return frappe.get_attr(hooks[index - 1] if index > 0 else CMD)
