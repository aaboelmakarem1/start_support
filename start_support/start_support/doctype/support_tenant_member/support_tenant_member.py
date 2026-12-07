# Copyright (c) 2026, Start Dynamics and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SupportTenantMember(Document):
	"""Child row: a customer contact who belongs to this tenant (Spec 1.2 §6.2).
	A Customer Administrator sees the customer's tickets only for their tenants."""
