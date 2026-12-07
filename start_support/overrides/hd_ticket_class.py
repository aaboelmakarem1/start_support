"""Guards on two Helpdesk HD Ticket document methods (Spec 1.2 §9.3), added with
`extend_doctype_class` so Helpdesk's code is not edited.

Document methods are called through `run_doc_method` or /api/v2/document/.../method/,
which `override_whitelisted_methods` never sees, so they are wrapped here instead.
- G1 `assign_agent`: Helpdesk only checks read permission, so a customer could
  assign agents to their own ticket. Agents only.
- G2 `get_last_communication` (decision P7): customers get the Communication without
  `bcc` and without internal-user addresses.
"""

import frappe
from frappe import _

from helpdesk.utils import is_agent
from start_support.permissions.customer_api import sanitize_row


class HDTicketGuards:
	@frappe.whitelist()
	def assign_agent(self, agent: str):
		if not is_agent():
			frappe.throw(_("Only agents can assign tickets."), frappe.PermissionError)
		return super().assign_agent(agent)

	@frappe.whitelist()
	def get_last_communication(self):
		communication = super().get_last_communication()
		if communication is None or is_agent():
			return communication
		return sanitize_row("Communication", communication.as_dict())
