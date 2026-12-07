"""Start Support rules on Helpdesk's HD Ticket, wired through doc_events in hooks.py (Spec 1.1 §3).

validate (runs after Helpdesk's own validate):
1. reject client changes to server-owned fields (risk R7);
2. set the source channel on insert;
3. derive the tenant on insert and when the customer changes (§3.4: never guess);
4. check tenant, project, product, category and team leader links (§3.3).
5. the state machine (start_support.lifecycle, Spec 1.3): transition check and queued events.
on_update: write a Tenant Changed event when an existing ticket's tenant changed, then
the queued lifecycle events and the stepper stage.
"""

import frappe
from frappe import _

from start_support import lifecycle, mapping, ticket_events
from start_support.server_write import is_server_write, server_write
from start_support.start_support.doctype.support_category.support_category import get_level
from start_support.start_support.doctype.support_tenant.support_tenant import (
	get_erpnext_customer,
)

# Set only by start_support server code (Spec 1.1 §3.2 "Server").
SERVER_OWNED_FIELDS = (
	"ss_tenant_id",
	"ss_needs_tenant_review",
	"ss_source_channel",
	"ss_stepper_stage",
	"ss_triaged_at",
	"ss_routed_at",
	"ss_assigned_at",
	"ss_closed_at",
	"ss_reopened_at",
)

# Roles that may resolve a "Needs tenant review" ticket by hand: the Support Manager,
# which is Helpdesk's Agent Manager role (Spec 1.2 §6.1, decision P1).
# Written outside the ticket's own save (ToDo hooks, Spec 1.3 W3) with update_modified
# off, so a copy loaded before an assignment still passes Frappe's timestamp check and
# carries the old values. For these, the stored value is kept instead of refusing the
# save (1.3 finding F2, reproduced by tests.test_lifecycle.TestStaleSave). A client still
# cannot set them: whatever it sends is replaced by the stored value.
SERVER_DERIVED_FIELDS = ("ss_stepper_stage", "ss_assigned_at")

TENANT_MANAGER_ROLES = ("Agent Manager",)

TENANT_EVENT_FLAG = "ss_tenant_event"


def validate(doc, method=None):
	reject_client_changes(doc)
	if doc.is_new():
		set_source_channel(doc)
	derive_tenant(doc)
	validate_tenant(doc)
	set_default_project(doc)
	validate_project(doc)
	validate_product(doc)
	validate_category(doc)
	validate_lead_user(doc)
	queue_tenant_event(doc)
	lifecycle.validate_transition(doc)


def on_update(doc, method=None):
	pending = doc.flags.pop(TENANT_EVENT_FLAG, None)
	if pending:
		ticket_events.record(doc.name, "Tenant Changed", **pending)
	lifecycle.write_events(doc)


# 1. Server-owned fields -----------------------------------------------------------


def reject_client_changes(doc):
	if is_server_write():
		return
	if doc.is_new():
		changed = [f for f in SERVER_OWNED_FIELDS if doc.get(f)]
	else:
		before = doc.get_doc_before_save()
		for f in SERVER_DERIVED_FIELDS:
			if before is not None and doc.has_value_changed(f):
				doc.set(f, before.get(f))
		changed = [f for f in SERVER_OWNED_FIELDS if doc.has_value_changed(f)]
	if changed:
		labels = ", ".join(doc.meta.get_label(f) for f in changed)
		frappe.throw(
			_("{0} can only be set by the system.").format(labels),
			frappe.PermissionError,
			title=_("Not allowed"),
		)


# 2. Source channel ------------------------------------------------------------------


def set_source_channel(doc):
	"""Spec 1.1 §3.2 #5. Integrations (Phases 3-4) set the channel themselves, in server_write."""
	if doc.ss_source_channel:
		return
	if doc.email_account:
		doc.ss_source_channel = "Email"
	elif doc.via_customer_portal:
		doc.ss_source_channel = "Portal"
	else:
		doc.ss_source_channel = "Agent"


# 3. Tenant derivation (Spec 1.1 §3.4) ---------------------------------------------


def derive_tenant(doc):
	"""1.1 §3.4 with the 1.4 rules: "Tenant required" (M3) and the contact (M4)."""
	if doc.is_new() or doc.has_value_changed("customer"):
		_derive(doc)
		return
	if doc.has_value_changed("contact") and doc.customer and not _tenant_set_by_hand(doc):
		before = doc.ss_tenant_id
		_derive(doc)
		if doc.ss_tenant_id != before:
			doc.flags[TENANT_EVENT_FLAG] = {"actor_type": "System", "reason": _("Derived from contact")}


def _derive(doc):
	if not doc.customer:
		doc.ss_tenant_id = None
		doc.ss_needs_tenant_review = 0
		return
	if doc.ss_tenant_id and is_server_write() and _tenant_customer(doc.ss_tenant_id) == doc.customer:
		doc.ss_needs_tenant_review = 0
		return
	tenant, needs_review, _basis = mapping.derive_tenant_for(doc.customer, doc.contact)
	doc.ss_tenant_id = tenant
	doc.ss_needs_tenant_review = needs_review


def _tenant_set_by_hand(doc) -> bool:
	"""A tenant chosen through set_ticket_tenant is never replaced by derivation (1.4 §5.2)."""
	return bool(
		doc.ss_tenant_id
		and frappe.db.exists(
			"Ticket Event",
			{"ticket": doc.name, "event_type": "Tenant Changed", "actor_type": "User", "to_value": doc.ss_tenant_id},
		)
	)


def validate_tenant(doc):
	if not doc.ss_tenant_id or not (doc.is_new() or doc.has_value_changed("ss_tenant_id")):
		return
	tenant = frappe.db.get_value(
		"Support Tenant", doc.ss_tenant_id, ["status", "hd_customer"], as_dict=True
	)
	if not tenant:
		frappe.throw(_("Tenant {0} does not exist.").format(frappe.bold(doc.ss_tenant_id)))
	if tenant.status != "Active":
		frappe.throw(_("Tenant {0} is not active.").format(frappe.bold(doc.ss_tenant_id)))
	if tenant.hd_customer != doc.customer:
		frappe.throw(
			_("Tenant {0} does not belong to customer {1}.").format(
				frappe.bold(doc.ss_tenant_id), frappe.bold(doc.customer or "-")
			)
		)


def queue_tenant_event(doc):
	"""Existing tickets only: a new ticket's tenant belongs in the Created event (step 1.3)."""
	if doc.is_new() or not doc.has_value_changed("ss_tenant_id"):
		return
	before = doc.get_doc_before_save()
	pending = doc.flags.get(TENANT_EVENT_FLAG) or {}
	if not pending:  # derived from a customer change
		pending = {
			"actor_type": "System",
			"reason": _("Customer changed from {0} to {1}").format(
				before.customer or "-", doc.customer or "-"
			),
		}
	pending.update(
		from_value=before.ss_tenant_id,
		to_value=doc.ss_tenant_id,
		data={"customer": doc.customer, "needs_tenant_review": doc.ss_needs_tenant_review},
	)
	doc.flags[TENANT_EVENT_FLAG] = pending


def _tenant_customer(tenant: str) -> str | None:
	return frappe.db.get_value("Support Tenant", tenant, "hd_customer")


@frappe.whitelist(methods=["POST"])
def set_ticket_tenant(ticket: str, tenant: str, reason: str):
	"""Resolve a "Needs tenant review" ticket: pick one of the customer's active tenants."""
	if not set(TENANT_MANAGER_ROLES) & set(frappe.get_roles()):
		frappe.throw(_("You are not allowed to set the tenant of a ticket."), frappe.PermissionError)
	if not (reason or "").strip():
		frappe.throw(_("A reason is required."))

	doc = frappe.get_doc("HD Ticket", ticket)
	doc.check_permission("write")
	doc.ss_tenant_id = tenant
	doc.ss_needs_tenant_review = 0
	doc.flags[TENANT_EVENT_FLAG] = {"actor_type": "User", "reason": reason.strip()}
	with server_write():
		doc.save()
	return {"ticket": doc.name, "tenant": doc.ss_tenant_id}


# 4. Link checks (Spec 1.1 §3.3) -----------------------------------------------------


def _changed(doc, fieldname) -> bool:
	return bool(doc.get(fieldname)) and (doc.is_new() or doc.has_value_changed(fieldname))


def set_default_project(doc):
	"""On insert: the tenant's default project, else the customer's only active project
	(1.4 M5). Several active projects: left empty for the agent."""
	if doc.is_new() and not doc.ss_project and doc.customer:
		doc.ss_project = mapping.default_project_for(doc.customer, doc.ss_tenant_id)


def validate_project(doc):
	if not (_changed(doc, "ss_project") or (doc.ss_project and doc.has_value_changed("customer"))):
		return
	if not doc.customer:
		frappe.throw(_("Set the customer before choosing a project."))
	erpnext_customer = get_erpnext_customer(doc.customer)
	if not erpnext_customer:
		frappe.throw(
			_("Customer {0} is not linked to an ERPNext Customer, so no project can be checked.").format(
				frappe.bold(doc.customer)
			)
		)
	project_customer = frappe.db.get_value("Project", doc.ss_project, "customer")
	if project_customer != erpnext_customer:
		frappe.throw(
			_("Project {0} does not belong to customer {1}.").format(
				frappe.bold(doc.ss_project), frappe.bold(doc.customer)
			),
			title=_("Project and customer do not match"),
		)


def validate_product(doc):
	if not (_changed(doc, "ss_product") or (doc.ss_product and doc.has_value_changed("ss_tenant_id"))):
		return
	if not frappe.db.get_value("Support Product", doc.ss_product, "is_active"):
		frappe.throw(_("Product {0} is not active.").format(frappe.bold(doc.ss_product)))
	if doc.ss_tenant_id:
		allowed = frappe.get_all(
			"Support Tenant Product",
			filters={"parent": doc.ss_tenant_id, "parenttype": "Support Tenant"},
			pluck="product",
		)
		if allowed and doc.ss_product not in allowed:
			frappe.throw(
				_("Product {0} is not licensed for tenant {1}.").format(
					frappe.bold(doc.ss_product), frappe.bold(doc.ss_tenant_id)
				)
			)


def validate_category(doc):
	if _changed(doc, "ss_category"):
		if get_level(doc.ss_category) != 1:
			frappe.throw(_("{0} is not a top-level category.").format(frappe.bold(doc.ss_category)))
		if not frappe.db.get_value("Support Category", doc.ss_category, "is_active"):
			frappe.throw(_("Category {0} is not active.").format(frappe.bold(doc.ss_category)))
	if doc.ss_subcategory and (_changed(doc, "ss_subcategory") or doc.has_value_changed("ss_category")):
		parent = frappe.db.get_value("Support Category", doc.ss_subcategory, "parent_support_category")
		if not doc.ss_category or parent != doc.ss_category:
			frappe.throw(
				_("Subcategory {0} does not belong to category {1}.").format(
					frappe.bold(doc.ss_subcategory), frappe.bold(doc.ss_category or "-")
				)
			)


def validate_lead_user(doc):
	if not (_changed(doc, "ss_lead_user") or (doc.ss_lead_user and doc.has_value_changed("agent_group"))):
		return
	if not frappe.db.get_value("HD Agent", {"user": doc.ss_lead_user, "is_active": 1}):
		frappe.throw(_("{0} is not an active agent.").format(frappe.bold(doc.ss_lead_user)))
	if not doc.agent_group:
		frappe.throw(_("Set the team before choosing a team leader."))
	if not frappe.db.exists(
		"HD Team Member", {"parent": doc.agent_group, "parenttype": "HD Team", "user": doc.ss_lead_user}
	):
		frappe.throw(
			_("{0} is not a member of team {1}.").format(
				frappe.bold(doc.ss_lead_user), frappe.bold(doc.agent_group)
			)
		)
