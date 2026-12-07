# Copyright (c) 2026, Start Dynamics and contributors
# For license information, please see license.txt

"""Ticket Event: append-only ticket lifecycle log (Spec 1.1 §4.2).

No role has write, create or delete permission. Because Administrator bypasses role
permissions, the controller itself refuses every update and every delete. Events are
created only through `start_support.ticket_events.record`.
"""

import frappe
from frappe import _
from frappe.model.document import Document


class TicketEventImmutableError(frappe.PermissionError):
	pass


class TicketEvent(Document):
	def validate(self):
		if not self.is_new():
			frappe.throw(
				_("Ticket Events are append-only and cannot be changed."),
				TicketEventImmutableError,
				title=_("Not allowed"),
			)

	def on_trash(self):
		frappe.throw(
			_("Ticket Events are append-only and cannot be deleted."),
			TicketEventImmutableError,
			title=_("Not allowed"),
		)
