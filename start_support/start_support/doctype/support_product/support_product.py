# Copyright (c) 2026, Start Dynamics and contributors
# For license information, please see license.txt

from frappe.model.document import Document


class SupportProduct(Document):
	"""A product Start Support gives support for (Spec 1.1 §4.3). Optional link to an ERPNext Item."""
