"""Customer, tenant and project mapping (Spec 1.4, approved 2026-12-07).

- `backfill_customers(dry_run=True)`: link ERPNext Customers that have no HD Customer
  (ERP -> HD only, contacts added as members). Dry run by default (decision M1).
- `tenant_required` / `on_tenant_insert` / `validate_hd_customer`: the per-customer
  "Tenant required" setting (decision M3).
- `derive_tenant_for`: the tenant rule used by the HD Ticket validate hook, including the
  contact rule (M4).
- `default_project_for`: the project default on new tickets (M5).
- `on_contact_update`: Contacts linked to a Customer become HD Customer members (M2).

Helpdesk's "Sync customers" button (`sync_hd_erpnext_customers`) is never used: it also
creates ERPNext Customers from unlinked HD Customers (risk N1).
"""

import frappe
from frappe import _
from frappe.utils import cint

from helpdesk.integrations.erpnext.utils import set_links
from helpdesk.utils import is_agent

TENANT_REQUIRED = "ss_tenant_required"
TENANT_REQUIRED_MANAGERS = ("Agent Manager",)
MEMBER_SKIP_USER_TYPES = ("System User",)


# --- Tenant required (M3) ------------------------------------------------------------------


def tenant_required(hd_customer: str | None) -> bool:
	if not hd_customer:
		return False
	return bool(cint(frappe.db.get_value("HD Customer", hd_customer, TENANT_REQUIRED)))


def on_tenant_insert(tenant, method=None):
	"""The customer's first Support Tenant switches "Tenant required" on (M3)."""
	if tenant.hd_customer and not tenant_required(tenant.hd_customer):
		frappe.db.set_value("HD Customer", tenant.hd_customer, TENANT_REQUIRED, 1)


def validate_hd_customer(doc, method=None):
	"""Only Support Manager (Agent Manager) changes "Tenant required" by hand. A customer
	with tenants keeps it on unless that manager turns it off."""
	if doc.is_new() or not doc.has_value_changed(TENANT_REQUIRED):
		return
	if not set(TENANT_REQUIRED_MANAGERS) & set(frappe.get_roles()):
		frappe.throw(
			_("Only a Support Manager can change {0}.").format(_("Tenant required")),
			frappe.PermissionError,
			title=_("Not allowed"),
		)


# --- tenant derivation (1.1 §3.4 + M3 + M4) -------------------------------------------------


def derive_tenant_for(hd_customer: str | None, contact: str | None) -> tuple[str | None, int, str]:
	"""(tenant, needs_review, basis). Never guesses."""
	from start_support.start_support.doctype.support_tenant.support_tenant import get_active_tenants

	if not hd_customer:
		return None, 0, "no customer"
	tenants = get_active_tenants(hd_customer)
	if len(tenants) == 1:
		return tenants[0], 0, "customer"
	if len(tenants) > 1:
		mine = contact_tenants(contact, tenants)
		if len(mine) == 1:
			return mine[0], 0, "contact"
		return None, 1, "several tenants"
	if tenant_required(hd_customer):
		return None, 1, "no active tenant"
	return None, 0, "tenant not required"


def contact_tenants(contact: str | None, tenants: list[str]) -> list[str]:
	if not contact or not tenants:
		return []
	return frappe.get_all(
		"Support Tenant Member",
		filters={"parenttype": "Support Tenant", "parent": ["in", tenants], "contact": contact},
		pluck="parent",
		distinct=True,
	)


# --- project default (1.1 + M5) -------------------------------------------------------------


def active_projects(erpnext_customer: str | None) -> list[str]:
	if not erpnext_customer:
		return []
	return frappe.get_all(
		"Project",
		filters={"customer": erpnext_customer, "status": "Open", "is_active": "Yes"},
		pluck="name",
		order_by="name",
	)


def default_project_for(hd_customer: str | None, tenant: str | None) -> str | None:
	from start_support.start_support.doctype.support_tenant.support_tenant import get_erpnext_customer

	if tenant:
		project = frappe.db.get_value("Support Tenant", tenant, "default_project")
		if project:
			return project
	projects = active_projects(get_erpnext_customer(hd_customer))
	return projects[0] if len(projects) == 1 else None


# --- contacts -> members (M2) ---------------------------------------------------------------


def customer_contacts(erpnext_customer: str) -> list[str]:
	return frappe.get_all(
		"Dynamic Link",
		filters={"parenttype": "Contact", "link_doctype": "Customer", "link_name": erpnext_customer},
		pluck="parent",
		distinct=True,
	)


def member_skip_reason(contact: str) -> str | None:
	"""Contacts of internal users never become customer members: Helpdesk would give
	their user a customer role, which 1.2 refuses on desk users."""
	user = frappe.db.get_value("Contact", contact, "user")
	if not user:
		return None
	if is_agent(user) or frappe.db.get_value("User", user, "user_type") in MEMBER_SKIP_USER_TYPES:
		return "internal user"
	return None


def add_members(hd_customer: str, contacts: list[str]) -> dict:
	doc = frappe.get_doc("HD Customer", hd_customer)
	present = {row.contact_name for row in doc.contacts}
	added, skipped = [], []
	for contact in contacts:
		if contact in present:
			continue
		reason = member_skip_reason(contact)
		if reason:
			skipped.append({"contact": contact, "reason": reason})
			continue
		doc.append("contacts", {"contact_name": contact, "is_manager": 0})
		added.append(contact)
	if added:
		doc.flags.ignore_erpnext_sync = True
		doc.save(ignore_permissions=True)
	return {"added": added, "skipped": skipped}


def on_contact_update(contact, method=None):
	"""A Contact linked to an ERPNext Customer becomes a member of its HD Customer.
	Removing the link keeps the membership (removing access is a manual step)."""
	for link in contact.links:
		if link.link_doctype != "Customer":
			continue
		hd_customer = frappe.db.get_value("HD Customer", {"erpnext_customer": link.link_name})
		if hd_customer:
			add_members(hd_customer, [contact.name])


# --- backfill (M1, M7) ----------------------------------------------------------------------


def backfill_customers(dry_run: bool = True) -> dict:
	"""`bench --site start.erp execute start_support.mapping.backfill_customers --kwargs "{'dry_run': 0}"`

	Dry run (default) writes nothing and returns the plan. A real run refuses to start if
	the plan has a collision or mirrored permissions that need review.
	"""
	dry_run = bool(cint(dry_run))
	plan = build_plan()
	if not dry_run and plan["blockers"]:
		frappe.throw(_("Backfill refused: {0}").format("; ".join(plan["blockers"])))
	if dry_run:
		return plan

	done = []
	for row in plan["customers"]:
		hd = frappe.get_doc(
			{
				"doctype": "HD Customer",
				"customer_name": row["customer"],
				"customer_type": row["customer_type"],
				"image": row["image"],
				TENANT_REQUIRED: 0,  # decision M3: existing customers start at "No"
			}
		)
		hd.flags.ignore_erpnext_sync = True  # never create an ERPNext Customer (M1)
		hd.insert(ignore_permissions=True)
		set_links(row["customer"], hd.name)
		members = add_members(hd.name, row["contacts"])
		done.append({"customer": row["customer"], "hd_customer": hd.name, **members})
	for hd_customer in plan["tenant_required_on"]:
		frappe.db.set_value("HD Customer", hd_customer, TENANT_REQUIRED, 1)
	plan["result"] = done
	return plan


def build_plan() -> dict:
	customers = frappe.get_all(
		"Customer",
		filters={"hd_customer": ["is", "not set"]},
		fields=["name", "customer_name", "customer_type", "image", "disabled"],
		order_by="creation asc",
	)
	blockers, rows = [], []
	for c in customers:
		existing = frappe.db.get_value("HD Customer", c.name, ["name", "erpnext_customer"], as_dict=True)
		if existing:
			blockers.append(f"HD Customer {c.name} already exists (linked to {existing.erpnext_customer or 'nothing'})")
			continue
		contacts = customer_contacts(c.name)
		rows.append(
			{
				"customer": c.name,
				"customer_type": c.customer_type,
				"image": c.image,
				"disabled": c.disabled,
				"contacts": contacts,
				"contacts_skipped": [
					{"contact": x, "reason": member_skip_reason(x)} for x in contacts if member_skip_reason(x)
				],
				"contacts_on_other_customers": [
					x for x in contacts if len(frappe.get_all(
						"Dynamic Link", filters={"parent": x, "parenttype": "Contact", "link_doctype": "Customer"}
					)) > 1
				],  # fmt: skip
				"active_projects": active_projects(c.name),
			}
		)
	mirrored = {
		"user_permissions": frappe.db.count("User Permission", {"allow": ["in", ["Customer", "HD Customer"]]}),
		"doc_shares": frappe.db.count("DocShare", {"share_doctype": ["in", ["Customer", "HD Customer"]]}),
	}
	if any(mirrored.values()):
		blockers.append(f"User Permissions / DocShares on Customer need review first: {mirrored}")
	unlinked_hd = frappe.get_all("HD Customer", filters={"erpnext_customer": ["is", "not set"]}, pluck="name")
	# M3: an existing customer that already has a tenant is switched on, as its first
	# tenant would have done had 1.4 existed then.
	with_tenants = set(frappe.get_all("Support Tenant", pluck="hd_customer", distinct=True))
	tenant_required_on = sorted(
		c for c in frappe.get_all("HD Customer", filters={TENANT_REQUIRED: 0}, pluck="name") if c in with_tenants
	)
	return {
		"customers": rows,
		"blockers": blockers,
		"mirrored": mirrored,
		"unlinked_hd_customers": unlinked_hd,
		"tenant_required_on": tenant_required_on,
		"totals": {
			"hd_customers_to_create": len(rows),
			"members_to_add": sum(len(r["contacts"]) - len(r["contacts_skipped"]) for r in rows),
			"erpnext_customers_to_create": 0,
			"tenants_to_create": 0,
		},
	}
