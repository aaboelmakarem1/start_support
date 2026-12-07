"""Write Ticket Events: the only way events are created (Spec 1.1 §4.2).

Phase 1 event types (Spec 1.1 §4.2, amendment S6). This module records events; the
lifecycle types (Created, Status Changed, Assignment Changed, Priority Changed,
Resolved, Reopened) are written by start_support.lifecycle (Spec 1.3). Tenant Changed
is written by start_support.overrides.hd_ticket (1.1).
"""

import json

import frappe
from frappe import _
from frappe.utils import now_datetime

EVENT_TYPES = (
	"Created",
	"Status Changed",
	"Assignment Changed",
	"Priority Changed",
	"Resolved",
	"Reopened",
	"Tenant Changed",
)
REASON_REQUIRED = ("Reopened", "Tenant Changed")
ACTOR_TYPES = ("User", "Customer", "System", "Integration")


def record(
	ticket: str,
	event_type: str,
	*,
	from_value=None,
	to_value=None,
	reason: str | None = None,
	data: dict | None = None,
	technical_snapshot: str | None = None,
	stage: str | None = None,
	actor: str | None = None,
	actor_type: str = "User",
	idempotency_key: str | None = None,
	occurred_at=None,
):
	"""Append one event. `technical_snapshot` goes to the permlevel-1 field, never into `data`.

	`occurred_at` defaults to now; only the 1.3 backfill passes the ticket's creation time.
	An event whose `idempotency_key` already exists is not written again (Spec 1.3 §5).
	"""
	if event_type not in EVENT_TYPES:
		frappe.throw(_("Unknown Ticket Event type {0}").format(frappe.bold(event_type)))
	if actor_type not in ACTOR_TYPES:
		frappe.throw(_("Unknown actor type {0}").format(frappe.bold(actor_type)))
	if event_type in REASON_REQUIRED and not (reason or "").strip():
		frappe.throw(_("A reason is required for {0}.").format(_(event_type)))

	if idempotency_key and frappe.db.exists("Ticket Event", {"idempotency_key": idempotency_key}):
		return None

	event = frappe.get_doc(
		{
			"doctype": "Ticket Event",
			"ticket": ticket,
			"event_type": event_type,
			"from_value": _as_text(from_value),
			"to_value": _as_text(to_value),
			"reason": reason,
			"data": json.dumps(data, default=str, sort_keys=True) if data else None,
			"technical_snapshot": technical_snapshot or None,
			"stage": stage,
			"occurred_at": occurred_at or now_datetime(),
			"actor": actor or frappe.session.user,
			"actor_type": actor_type,
			"idempotency_key": idempotency_key or None,
		}
	)
	event.insert(ignore_permissions=True)
	return event


def _as_text(value):
	if value is None or value == "":
		return None
	return str(value)
