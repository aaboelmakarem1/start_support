"""HD Ticket scope narrowing (Spec 1.2 §4 and §6, approved 2026-12-07).

Frappe ANDs these hooks with Helpdesk's own (hd_ticket.has_permission and
hd_ticket.permission_query), so they can only take access away, never add it.

Internal users (active HD Agents):
- Agent Manager, Support Management, System Manager and plain Agents (Customer
  Service): no narrowing (they see what Helpdesk lets them see).
- Team Leader, Technical, Consultant, Project Manager, Sales: the union of their
  scopes, plus tickets they raised, lead or are assigned to.
- Sales and Management are read-only unless they also hold a writing role.

Customers:
- End users: Helpdesk already limits them to their own tickets.
- Customer Administrators (HD Customer Member.is_manager): their own tickets plus
  the tickets of each managed customer that sit in a tenant they belong to (D3).
  Tickets flagged "Needs Tenant Review" have no tenant, so they only see their own.
"""

import json

import frappe

from helpdesk.utils import get_customers
from start_support.permissions.roles import (
	PROJECT_MANAGER,
	SALES,
	TEAM_LEADER,
	is_internal,
	is_read_only,
	scoped_roles,
)

# Permission types a read-only user keeps.
READ_PTYPES = frozenset({"read", "select", "report", "export", "print"})

T = "`tabHD Ticket`"


# --- hooks -------------------------------------------------------------------------


def permission_query_conditions(user: str | None = None) -> str:
	user = user or frappe.session.user
	if user == "Administrator":
		return ""
	if is_internal(user):
		scopes = scoped_roles(user)
		return _internal_scope_sql(user, scopes) if scopes else ""
	pairs = customer_tenant_scope(user)
	return _customer_scope_sql(user, pairs) if pairs is not None else ""


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	ptype = ptype or "read"
	if user == "Administrator":
		return True
	if is_internal(user):
		if ptype not in READ_PTYPES and is_read_only(user):
			return False
		if doc.is_new():
			return True
		scopes = scoped_roles(user)
		return in_internal_scope(doc, user, scopes) if scopes else True
	return _customer_may_access(doc, user)


# --- internal scope ------------------------------------------------------------------


def _internal_scope_sql(user: str, scopes: set[str]) -> str:
	u = frappe.db.escape(user)
	parts = [
		f"{T}.owner = {u}",
		f"{T}.raised_by = {u}",
		f"{T}.ss_lead_user = {u}",
		f"JSON_SEARCH({T}._assign, 'one', {u}) IS NOT NULL",
	]
	if TEAM_LEADER in scopes:
		parts.append(
			f"{T}.agent_group IN (SELECT parent FROM `tabHD Team Member` "
			f"WHERE user = {u} AND parenttype = 'HD Team')"
		)
	if scopes & {PROJECT_MANAGER, SALES}:
		parts.append(
			f"{T}.ss_project IN (SELECT parent FROM `tabProject User` "
			f"WHERE user = {u} AND parenttype = 'Project')"
		)
	if SALES in scopes:
		parts.append(
			f"{T}.customer IN (SELECT hc.name FROM `tabHD Customer` hc "
			f"INNER JOIN `tabCustomer` c ON c.name = hc.erpnext_customer "
			f"WHERE c.account_manager = {u})"
		)
	return "(" + " OR ".join(parts) + ")"


def in_internal_scope(doc, user: str, scopes: set[str]) -> bool:
	if user in (doc.owner, doc.get("raised_by"), doc.get("ss_lead_user")):
		return True
	if user in _assignees(doc):
		return True
	if TEAM_LEADER in scopes and doc.get("agent_group"):
		if frappe.db.exists(
			"HD Team Member", {"parent": doc.agent_group, "parenttype": "HD Team", "user": user}
		):
			return True
	if scopes & {PROJECT_MANAGER, SALES} and doc.get("ss_project"):
		if frappe.db.exists("Project User", {"parent": doc.ss_project, "parenttype": "Project", "user": user}):
			return True
	if SALES in scopes and doc.get("customer"):
		erpnext_customer = frappe.db.get_value("HD Customer", doc.customer, "erpnext_customer")
		if erpnext_customer and frappe.db.get_value("Customer", erpnext_customer, "account_manager") == user:
			return True
	return False


def _assignees(doc) -> list[str]:
	raw = doc.get("_assign")
	if raw is None and doc.name:
		raw = frappe.db.get_value("HD Ticket", doc.name, "_assign")
	try:
		return json.loads(raw or "[]") or []
	except (TypeError, ValueError):
		return []


# --- customer scope ------------------------------------------------------------------


def customer_tenant_scope(user: str) -> dict[str, list[str]] | None:
	"""For a Customer Administrator: {managed HD Customer: [tenants they may see]}.
	None for a user who manages no customer (Helpdesk's own rule is enough).

	Membership is explicit (Support Tenant Member). Decision P6: when the user is in
	no member table of that customer and the customer has exactly one active tenant,
	they belong to that tenant.
	"""
	managed = [c["name"] for c in get_customers(user, get_roles=True) if c.get("is_manager")]
	if not managed:
		return None
	contact = frappe.db.get_value("Contact", {"user": user})
	scope = {}
	for customer in managed:
		tenants = frappe.get_all(
			"Support Tenant", filters={"hd_customer": customer}, fields=["name", "status"], order_by="name"
		)
		names = [t.name for t in tenants]
		explicit = (
			frappe.get_all(
				"Support Tenant Member",
				filters={"parenttype": "Support Tenant", "parent": ["in", names], "contact": contact},
				pluck="parent",
				distinct=True,
			)
			if names and contact
			else []
		)
		if explicit:
			scope[customer] = sorted(explicit)
		else:
			active = [t.name for t in tenants if t.status == "Active"]
			scope[customer] = active if len(active) == 1 else []
	return scope


def _customer_scope_sql(user: str, pairs: dict[str, list[str]]) -> str:
	u = frappe.db.escape(user)
	parts = [f"{T}.owner = {u}", f"{T}.contact = {u}", f"{T}.raised_by = {u}"]
	for customer, tenants in pairs.items():
		if tenants:
			in_list = ", ".join(frappe.db.escape(t) for t in tenants)
			parts.append(f"({T}.customer = {frappe.db.escape(customer)} AND {T}.ss_tenant_id IN ({in_list}))")
	return "(" + " OR ".join(parts) + ")"


def _customer_may_access(doc, user: str) -> bool:
	if doc.is_new():
		return True
	if user in (doc.owner, doc.get("contact"), doc.get("raised_by")):
		return True
	pairs = customer_tenant_scope(user)
	if pairs and doc.get("customer") in pairs:
		return bool(doc.get("ss_tenant_id")) and doc.ss_tenant_id in pairs[doc.customer]
	# Not a managed customer's ticket: Helpdesk's own hook decides (and refuses).
	return True
