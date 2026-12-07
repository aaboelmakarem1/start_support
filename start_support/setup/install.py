"""Idempotent setup run after every migrate (Spec 1.1 §6).

Helpdesk owns the "Default" HD Ticket Template, so its rows are not shipped as a
fixture (that would overwrite user edits on every migrate). This step only ADDS the
Start Support rows that are missing and never changes or removes existing rows.
The agent ticket sidebar shows custom fields only from this template
(helpdesk/ticket_fields.py, desk TicketDetailsTab.vue).
"""

import frappe

DEFAULT_TEMPLATE = "Default"

# Shown to agents only. Permlevel-1 fields (technical resolution, root cause) are
# deliberately absent.
AGENT_TEMPLATE_FIELDS = (
	"ss_tenant_id",
	"ss_needs_tenant_review",
	"ss_project",
	"ss_product",
	"ss_category",
	"ss_subcategory",
	"ss_impact",
	"ss_urgency",
	"ss_lead_user",
	"ss_source_channel",
	"ss_stepper_stage",
)


def after_migrate():
	add_default_template_fields()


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
		template.append(
			"fields",
			{"fieldname": fieldname, "required": 0, "visible_to": "Agents", "editable_after_creation": 0},
		)
	template.flags.ignore_permissions = True
	template.save()
