# Copyright (c) 2026, Start Dynamics and contributors
# For license information, please see license.txt

"""Support Tenant: maps a SaaS tenant to a helpdesk customer (Spec 1.1 §4.1)."""

import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import now_datetime

# Tenant IDs are opaque references from the SaaS tenant registry (PRD §7.1, §11.2).
TENANT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")

# A change to any of these re-establishes the tenant-to-customer link.
MAPPING_FIELDS = ("tenant_id", "hd_customer", "verification_source")


class SupportTenant(Document):
	def validate(self):
		self.tenant_id = (self.tenant_id or "").strip()
		if not TENANT_ID_PATTERN.match(self.tenant_id):
			frappe.throw(
				_("Tenant ID {0} is not valid. Use 1-64 letters, digits, '.', '_' or '-'.").format(
					frappe.bold(self.tenant_id)
				),
				title=_("Invalid Tenant ID"),
			)
		self.validate_products()
		self.validate_members()
		self.validate_default_project()
		self.set_verification()

	def after_insert(self):
		# Spec 1.4 M3: the customer's first tenant switches "Tenant required" on.
		from start_support.mapping import on_tenant_insert

		on_tenant_insert(self)

	def validate_products(self):
		seen = set()
		for row in self.products:
			if row.product in seen:
				frappe.throw(_("Product {0} is listed twice.").format(frappe.bold(row.product)))
			seen.add(row.product)

	def validate_members(self):
		"""Members must be contacts of the tenant's customer (Spec 1.2 §6.2)."""
		customer_contacts = set(
			frappe.get_all(
				"HD Customer Member",
				filters={"parenttype": "HD Customer", "parent": self.hd_customer},
				pluck="contact_name",
			)
		)
		seen = set()
		for row in self.members:
			if row.contact in seen:
				frappe.throw(_("Contact {0} is listed twice.").format(frappe.bold(row.contact)))
			seen.add(row.contact)
			if row.contact not in customer_contacts:
				frappe.throw(
					_("Contact {0} is not a member of customer {1}.").format(
						frappe.bold(row.contact), frappe.bold(self.hd_customer)
					),
					title=_("Contact and customer do not match"),
				)

	def validate_default_project(self):
		if not self.default_project:
			return
		erpnext_customer = get_erpnext_customer(self.hd_customer)
		project_customer = frappe.db.get_value("Project", self.default_project, "customer")
		if not erpnext_customer or project_customer != erpnext_customer:
			frappe.throw(
				_("Default project {0} does not belong to customer {1}.").format(
					frappe.bold(self.default_project), frappe.bold(self.hd_customer)
				),
				title=_("Project and customer do not match"),
			)

	def set_verification(self):
		if self.is_new() or any(self.has_value_changed(f) for f in MAPPING_FIELDS):
			self.verified_by = frappe.session.user
			self.verified_on = now_datetime()


def get_erpnext_customer(hd_customer: str | None) -> str | None:
	"""The ERPNext Customer bridged to an HD Customer by Helpdesk's ERPNext sync (Spec 1.1 S1)."""
	if not hd_customer:
		return None
	return frappe.db.get_value("HD Customer", hd_customer, "erpnext_customer") or None


def get_active_tenants(hd_customer: str) -> list[str]:
	return frappe.get_all(
		"Support Tenant",
		filters={"hd_customer": hd_customer, "status": "Active"},
		pluck="name",
		order_by="name",
	)
