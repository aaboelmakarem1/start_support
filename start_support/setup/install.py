"""Idempotent setup run after every migrate (Spec 1.1 §6, Spec 1.2 §12).

Helpdesk owns the "Default" HD Ticket Template, so its rows are not shipped as a
fixture (that would overwrite user edits on every migrate). This step only ADDS the
Start Support rows that are missing and never changes or removes existing rows.
The agent ticket sidebar shows custom fields only from this template
(helpdesk/ticket_fields.py, desk TicketDetailsTab.vue).
"""

import frappe

DEFAULT_TEMPLATE = "Default"

# Shown to agents only. Helpdesk hides every row the session user cannot read
# (helpdesk/ticket_fields.py: unreadable_fields), so the permlevel-1 Technical
# Resolution row reaches only Team Leader, Technical, Support Manager and Management
# (read-only). Resolution Details and Technical Resolution let agents resolve from the
# agent screen (Spec 1.3 T7; decision 2026-12-07, item 2). Root cause stays off.
AGENT_TEMPLATE_FIELDS = (
	"ss_tenant_id",
	"ss_needs_tenant_review",
	"customer",  # Spec 1.5 §7: the new-ticket page needs it for the project picker
	"ss_project",
	"ss_product",
	"ss_category",
	"ss_subcategory",
	"ss_impact",
	"ss_urgency",
	"ss_lead_user",
	"ss_source_channel",
	"ss_stepper_stage",
	"resolution_details",
	"ss_technical_resolution",
)


def after_migrate():
	from start_support.setup.permissions import (
		check_helpdesk_perm_drift,
		ensure_roles,
		ensure_ticket_permissions,
	)

	ensure_roles()  # Spec 1.2 §3
	ensure_ticket_permissions()  # Spec 1.2 §5
	check_helpdesk_perm_drift()  # Spec 1.2 R2
	add_default_template_fields()
	from start_support.lifecycle import ensure_statuses

	ensure_statuses()  # Spec 1.3 §3
	from start_support.setup.workspace import ensure_workspace

	ensure_workspace()  # Spec 1.5: brand, "Pending Customer" label, project picker script


def add_default_template_fields():
	if not frappe.db.exists("HD Ticket Template", DEFAULT_TEMPLATE):
		return
	meta = frappe.get_meta("HD Ticket")
	template = frappe.get_doc("HD Ticket Template", DEFAULT_TEMPLATE)
	present = {row.fieldname for row in template.fields}
	missing = [f for f in AGENT_TEMPLATE_FIELDS if f not in present and meta.has_field(f)]
	if not missing:
		return
	for fieldname in missing:
		row = template.append(
			"fields",
			{"fieldname": fieldname, "required": 0, "visible_to": "Agents", "editable_after_creation": 0},
		)
		# Place a row before the next listed field that is already there (Spec 1.5: the
		# customer row goes before Project), so the new-ticket form reads in order.
		after = AGENT_TEMPLATE_FIELDS[AGENT_TEMPLATE_FIELDS.index(fieldname) + 1 :]
		anchor = next((r for r in template.fields if r.fieldname in after and r is not row), None)
		if anchor:
			template.fields.remove(row)
			template.fields.insert(template.fields.index(anchor), row)
	for idx, r in enumerate(template.fields, start=1):
		r.idx = idx
	template.flags.ignore_permissions = True
	template.save()
