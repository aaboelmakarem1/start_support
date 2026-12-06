"""Start Support extensions for Helpdesk's HD Ticket, wired through doc_events in hooks.py.

Phase 0 PoC only: proves a start_support doc_event runs on HD Ticket without editing helpdesk.
"""

import re

import frappe
from frappe import _

# Tenant IDs are opaque references from the SaaS tenant registry (PRD §7.1, §11.2).
TENANT_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")


def validate(doc, method=None):
	"""HD Ticket `validate`: normalise and check `ss_tenant_id`."""
	value = (doc.get("ss_tenant_id") or "").strip()
	doc.ss_tenant_id = value or None

	if value and not TENANT_ID_PATTERN.match(value):
		frappe.throw(
			_("Tenant ID {0} is not valid. Use 1-64 letters, digits, '.', '_' or '-'.").format(
				frappe.bold(value)
			),
			title=_("Invalid Tenant ID"),
		)
