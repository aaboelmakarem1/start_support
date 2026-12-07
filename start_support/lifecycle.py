"""Ticket state machine, lifecycle events and stepper stage (Spec 1.3, approved 2026-12-07).

Wiring (hooks.py and the HD Ticket class mixin):
- HD Ticket `validate` -> `validate_transition`: checks the status pair, the role and the
  required fields, sets lifecycle timestamps and queues events in `doc.flags`.
- HD Ticket `on_update` -> `write_events`: writes the queued events, catches status
  changes that skipped validate (W5: auto-close) and stores the derived stage.
- ToDo `on_update` / `on_trash` -> `on_todo_change`: assignment events (W3, K-8).
- HD Ticket `on_trash` (mixin) -> `block_delete`: a ticket with events is never deleted (K-7).

The matrix is data (`RULES`): widening it needs no code change (risk L1).
"""

import json
from dataclasses import dataclass, field

import frappe
from frappe import _
from frappe.utils import cint, now_datetime, strip_html

from helpdesk.utils import is_agent
from start_support import ticket_events
from start_support.permissions.roles import (
	CONSULTANT,
	CUSTOMER_ROLES,
	PROJECT_MANAGER,
	SUPPORT_MANAGER,
	TEAM_LEADER,
	TECHNICAL,
	is_read_only,
)

TICKET = "HD Ticket"

# --- statuses (Spec 1.3 §3) ------------------------------------------------------------

OPEN = "Open"
TRIAGED = "Triaged"
IN_PROGRESS = "In Progress"
REPLIED = "Replied"  # "Pending Customer" (decision T1; see the build record on the label)
PENDING_INTERNAL = "Pending Internal"
RESOLVED = "Resolved"
CLOSED = "Closed"
CANCELLED = "Cancelled"

ACTIVE = (OPEN, TRIAGED, IN_PROGRESS, REPLIED, PENDING_INTERNAL)
FINISHED = (RESOLVED, CLOSED, CANCELLED)  # category Resolved

# Created by after_migrate when missing; never renamed or deleted. Pending Internal keeps
# the SLA running (category Open, decision T7).
NEW_STATUSES = (
	{"label_agent": TRIAGED, "category": "Open", "label_customer": "Open", "color": "Black"},
	{"label_agent": IN_PROGRESS, "category": "Open", "label_customer": "In Progress", "color": "Yellow"},
	{"label_agent": PENDING_INTERNAL, "category": "Open", "label_customer": "In Progress", "color": "Violet"},
	{"label_agent": CANCELLED, "category": "Resolved", "label_customer": "Cancelled", "color": "Gray"},
)  # fmt: skip
# Dropdown order (decision 2026-12-07, item 6). Set once by patch v1_3.set_status_order
# and for statuses created later; an admin may change it afterwards.
STATUS_ORDER = (OPEN, TRIAGED, IN_PROGRESS, REPLIED, PENDING_INTERNAL, RESOLVED, CLOSED, CANCELLED)

TECHNICAL_RESOLUTION_TYPES = ("Bug", "Incident")  # decision T3

# --- actors ----------------------------------------------------------------------------

CS, TL, TECH, BC, PM, AM = "CS", "TL", "TECH", "BC", "PM", "AM"
CUST, SYS = "CUST", "SYS"
INTERNAL = frozenset({CS, TL, TECH, BC, PM, AM})
ROLE_TOKENS = {
	TEAM_LEADER: TL,
	TECHNICAL: TECH,
	CONSULTANT: BC,
	PROJECT_MANAGER: PM,
	SUPPORT_MANAGER: AM,
}


def actor_tokens(user: str) -> set[str]:
	"""The matrix roles a user acts as. Read-only users (Sales, Management) act as none."""
	roles = set(frappe.get_roles(user))
	if is_agent(user):
		if is_read_only(user):
			return set()
		tokens = {token for role, token in ROLE_TOKENS.items() if role in roles}
		# Customer Service = an agent with no other Start Support role (Spec 1.2 §3.1).
		return tokens or {CS}
	if roles & set(CUSTOMER_ROLES):
		return {CUST}
	return set()


# --- the transition matrix (Spec 1.3 §4) ------------------------------------------------


@dataclass(frozen=True)
class Rule:
	id: str
	sources: tuple
	target: str
	roles: frozenset = frozenset()
	system: bool = False  # SYS paths (email, scheduler, merge, feedback) expect this pair
	requires: tuple = ()  # ticket fields that must be filled
	assigned: bool = False  # T2: an open assignee and a team
	resolution: frozenset = frozenset()  # roles that must fill the resolution (T7, T9)
	reason: frozenset = frozenset()  # roles that must give a reason
	extra: dict = field(default_factory=dict)


RULES = (
	Rule("T1", (OPEN,), TRIAGED, frozenset({CS, TL, AM}),
		requires=("ticket_type", "priority", "ss_category", "ss_product")),
	Rule("T2", (OPEN, TRIAGED), IN_PROGRESS, INTERNAL, assigned=True),
	Rule("T3", (TRIAGED, IN_PROGRESS, PENDING_INTERNAL), REPLIED, INTERNAL, system=True),
	Rule("T4", (TRIAGED, IN_PROGRESS, REPLIED), PENDING_INTERNAL, INTERNAL, reason=INTERNAL),
	Rule("T5", (REPLIED, PENDING_INTERNAL), IN_PROGRESS, INTERNAL),
	Rule("T6", (REPLIED,), OPEN, system=True),
	# T6b (decision 2026-12-07, item 3): Helpdesk returns any replied-to ticket to the
	# reopen status; a customer reply on an active ticket is a normal transition.
	Rule("T6b", (TRIAGED, IN_PROGRESS, PENDING_INTERNAL), OPEN, system=True),
	Rule("T7", ACTIVE, RESOLVED, INTERNAL, resolution=INTERNAL),
	Rule("T8", (RESOLVED,), CLOSED, INTERNAL | {CUST}, system=True),
	Rule("T9", ACTIVE, CLOSED, frozenset({AM, CUST}), system=True, resolution=frozenset({AM})),
	Rule("T10", (RESOLVED, CLOSED), OPEN, INTERNAL, system=True, reason=INTERNAL),
	Rule("T11", ACTIVE, CANCELLED, frozenset({TL, AM}), reason=frozenset({TL, AM})),
	Rule("T12", (CANCELLED,), OPEN, frozenset({AM}), reason=frozenset({AM})),
)  # fmt: skip

# T1a: a ticket flagged for tenant review cannot move past Triaged.
TENANT_REVIEW_BLOCKS = (IN_PROGRESS, REPLIED, PENDING_INTERNAL, RESOLVED)


class InvalidTransitionError(frappe.ValidationError):
	pass


class TicketHasEventsError(frappe.ValidationError):
	pass


def find_rule(source: str, target: str) -> Rule | None:
	return next((r for r in RULES if source in r.sources and r.target == target), None)


def allowed_targets(source: str, tokens: set[str]) -> list[str]:
	return [r.target for r in RULES if source in r.sources and r.roles & tokens]


# --- flags set by our whitelisted methods -----------------------------------------------

REASON_FLAG = "ss_transition_reason"
QUEUE_FLAG = "ss_lifecycle_events"
STATUS_QUEUED_FLAG = "ss_status_queued"


def is_system_path(doc) -> bool:
	"""Server paths Helpdesk marks with flags (Spec 1.3 §4 "Server paths are trusted")."""
	f = doc.flags
	return bool(
		f.get("customer_reply_reopen")  # portal reply
		or f.get("new_communication")  # incoming email / agent reply
		or f.get("ignore_closed_ticket_guard")  # email feedback close
		or f.get("ignore_validate")  # auto-close (seen only in on_update)
		or (doc.is_merged and doc.has_value_changed("is_merged"))  # merge
		or frappe.session.user == "Guest"
	)


def system_actor(doc, source: str, target: str) -> tuple[str, str, dict]:
	"""(actor, actor_type, data) for a server path."""
	f = doc.flags
	if f.get("customer_reply_reopen"):
		return frappe.session.user, "Customer", {"via": "portal_reply"}
	if f.get("new_communication") and target in (OPEN, doc.ticket_reopen_status, doc.default_open_status):
		return f.get("reopened_by") or doc.raised_by or frappe.session.user, "Customer", {"via": "email"}
	if f.get("new_communication"):
		return frappe.session.user, "User", {"via": "agent_reply"}
	if f.get("ignore_closed_ticket_guard"):
		return doc.raised_by or frappe.session.user, "Customer", {"via": "email_feedback"}
	if f.get("ignore_validate"):
		return "Administrator", "System", {"via": "auto_close"}
	if doc.is_merged and doc.has_value_changed("is_merged"):
		return frappe.session.user, "User", {"via": "merge", "merged_with": doc.merged_with}
	return frappe.session.user, "System", {"via": "system"}


# --- validate: check and queue -----------------------------------------------------------


def validate_transition(doc, method=None):
	"""HD Ticket validate (after Helpdesk's and 1.1's checks)."""
	if doc.is_new():
		# The Created event is written by write_events/_ensure_created (see there).
		_set_timestamps_on_insert(doc)
		return

	before = doc.get_doc_before_save()
	if before is None:
		return
	if doc.has_value_changed("status") and before.status != doc.status:
		_check_and_queue_status(doc, before)
	if doc.has_value_changed("priority") and before.priority != doc.priority:
		_queue(doc, "Priority Changed", from_value=before.priority, to_value=doc.priority)
	if (before.agent_group or None) != (doc.agent_group or None):
		_queue(
			doc,
			"Assignment Changed",
			from_value=before.agent_group,
			to_value=doc.agent_group,
			data={"kind": "team"},
		)
		if doc.agent_group and not doc.ss_routed_at:
			doc.ss_routed_at = now_datetime()


def _check_and_queue_status(doc, before):
	source, target = before.status, doc.status
	rule = find_rule(source, target)
	reason = (doc.flags.get(REASON_FLAG) or "").strip() or None

	if is_system_path(doc):
		actor, actor_type, data = system_actor(doc, source, target)
		if not (rule and rule.system):
			# Decision T4: never refuse a server path; log it and record it as unexpected.
			data["unexpected"] = 1
			frappe.log_error(
				title="Start Support: unexpected status transition",
				message=f"{doc.name}: {source} -> {target} on a server path ({data.get('via')}).",
			)
		if not reason and actor_type == "Customer" and _category(source) == "Resolved":
			reason = _("Customer replied") if data.get("via") in ("portal_reply", "email") else None
		_queue_status_events(doc, before, rule, actor=actor, actor_type=actor_type, data=data, reason=reason)
		return

	tokens = actor_tokens(frappe.session.user)
	if not rule or not (rule.roles & tokens):
		targets = allowed_targets(source, tokens)
		frappe.throw(
			_("You cannot change the status from {0} to {1}. Allowed: {2}.").format(
				frappe.bold(source), frappe.bold(target), ", ".join(targets) or _("none")
			),
			InvalidTransitionError,
			title=_("Status change not allowed"),
		)
	missing = _missing_requirements(doc, rule, tokens, reason)
	if missing:
		frappe.throw(
			_("Before changing the status from {0} to {1}: {2}.").format(
				frappe.bold(source), frappe.bold(target), "; ".join(missing)
			),
			InvalidTransitionError,
			title=_("Status change not allowed"),
		)
	actor_type = "Customer" if CUST in tokens else "User"
	_queue_status_events(doc, before, rule, actor=frappe.session.user, actor_type=actor_type, data={}, reason=reason)


def _missing_requirements(doc, rule: Rule, tokens: set[str], reason) -> list[str]:
	missing = []
	for fieldname in rule.requires:
		if not doc.get(fieldname):
			missing.append(_("set {0}").format(doc.meta.get_label(fieldname)))
	if rule.target in TENANT_REVIEW_BLOCKS and cint(doc.ss_needs_tenant_review):
		missing.append(_("resolve the tenant (the ticket needs tenant review)"))
	if rule.assigned:
		if not doc.agent_group:
			missing.append(_("set the team"))
		if not open_assignees(doc.name):
			missing.append(_("assign the ticket"))
	if rule.resolution & tokens:
		if not _filled(doc.resolution_details):
			missing.append(_("fill {0}").format(doc.meta.get_label("resolution_details")))
		if doc.ticket_type in TECHNICAL_RESOLUTION_TYPES and not _filled(doc.ss_technical_resolution):
			missing.append(
				_("fill {0} (required for {1} tickets)").format(
					doc.meta.get_label("ss_technical_resolution"), doc.ticket_type
				)
			)
	if rule.reason & tokens and not reason:
		missing.append(_("give a reason (use Reopen or Change status with a reason)"))
	return missing


def _queue_status_events(doc, before, rule, *, actor, actor_type, data, reason):
	source, target = before.status, doc.status
	if rule:
		data = {**data, "rule": rule.id}
	doc.flags[STATUS_QUEUED_FLAG] = True
	common = {"actor": actor, "actor_type": actor_type}
	_queue(doc, "Status Changed", from_value=source, to_value=target, reason=reason, data=data, **common)

	if target == RESOLVED:
		_queue(doc, "Resolved", from_value=source, to_value=target, data=data, **common)
	if target == TRIAGED and not doc.ss_triaged_at:
		doc.ss_triaged_at = now_datetime()
	if target in (CLOSED, CANCELLED):
		doc.ss_closed_at = now_datetime()
	if _category(source) == "Resolved" and _category(target) != "Resolved":
		doc.ss_reopened_at = now_datetime()
		history, snapshot = _reopen_history(before)
		_queue(
			doc,
			"Reopened",
			from_value=source,
			to_value=target,
			reason=reason or _("Reopened"),
			data={**data, **history},
			technical_snapshot=snapshot,
			**common,
		)


def _reopen_history(before) -> tuple[dict, str | None]:
	"""Spec 1.3 §6: what the ticket looked like when it was resolved."""
	history = {
		"previous_status": before.status,
		"resolution_date": before.resolution_date,
		"resolution_details": before.resolution_details,
		"first_responded_on": before.first_responded_on,
	}
	technical = {
		"ss_technical_resolution": before.get("ss_technical_resolution"),
		"ss_root_cause": before.get("ss_root_cause"),
	}
	snapshot = json.dumps(technical, default=str, sort_keys=True) if any(technical.values()) else None
	return history, snapshot


def _queue(doc, event_type, *, from_value=None, to_value=None, reason=None, data=None,
		   technical_snapshot=None, actor=None, actor_type=None):  # fmt: skip
	queue = doc.flags.get(QUEUE_FLAG) or []
	queue.append(
		{
			"event_type": event_type,
			"from_value": from_value,
			"to_value": to_value,
			"reason": reason,
			"data": data or None,
			"technical_snapshot": technical_snapshot,
			"actor": actor or frappe.session.user,
			"actor_type": actor_type or _session_actor_type(),
		}
	)
	doc.flags[QUEUE_FLAG] = queue


def _session_actor_type() -> str:
	user = frappe.session.user
	if user == "Guest":
		return "System"
	return "User" if is_agent(user) or "System Manager" in frappe.get_roles(user) else "Customer"


def _created_actor(doc) -> dict:
	if doc.ss_source_channel == "Email":
		return {"actor": doc.raised_by or frappe.session.user, "actor_type": "Customer"}
	return {"actor": frappe.session.user, "actor_type": _session_actor_type()}


def _created_data(doc) -> dict:
	return {
		"channel": doc.ss_source_channel,
		"priority": doc.priority,
		"agent_group": doc.agent_group,
		"tenant": doc.ss_tenant_id,
		"needs_tenant_review": cint(doc.ss_needs_tenant_review),
	}


def _set_timestamps_on_insert(doc):
	if doc.agent_group and not doc.ss_routed_at:
		doc.ss_routed_at = now_datetime()


# --- on_update: write ---------------------------------------------------------------------


def write_events(doc, method=None):
	"""HD Ticket on_update (also runs on insert)."""
	created = _ensure_created(doc)
	queue = doc.flags.pop(QUEUE_FLAG, None) or []
	status_queued = doc.flags.pop(STATUS_QUEUED_FLAG, None)
	before = doc.get_doc_before_save()
	if not status_queued and before is not None and before.status != doc.status:
		# W5: a save that skipped validate (auto-close) or any future path that does.
		_queue_fallback(doc, before, queue)
	if not queue and not created:
		return
	stage = derive_stage(_event_rows(doc.name) + queue, _ticket_state(doc))
	stamp = str(doc.modified)
	for index, event in enumerate(queue):
		key = f"{doc.name}:{event['event_type']}:{stamp}:{event['to_value'] or ''}"
		if _same_key(queue, index):
			key = f"{key}:{index}"
		ticket_events.record(doc.name, stage=stage, idempotency_key=key, **event)
	if stage and stage != doc.ss_stepper_stage:
		doc.db_set("ss_stepper_stage", stage, update_modified=False)


def _ensure_created(doc):
	"""W1: the ticket's one Created event (key `<ticket>:Created`).

	Helpdesk's after_insert saves the ticket again through its first Communication, and
	that nested save can apply an Assignment Rule before the insert's own on_update
	runs. So the first lifecycle write for a ticket, whichever it is, writes Created.
	"""
	if frappe.db.exists("Ticket Event", {"ticket": doc.name, "event_type": "Created"}):
		return False
	ticket_events.record(
		doc.name,
		"Created",
		to_value=doc.status,
		data=_created_data(doc),
		stage="Received",
		occurred_at=doc.creation,
		idempotency_key=f"{doc.name}:Created",
		**_created_actor(doc),
	)
	return True


def _same_key(queue, index) -> bool:
	this = queue[index]
	return any(
		e["event_type"] == this["event_type"] and e["to_value"] == this["to_value"] for e in queue[:index]
	)


def _queue_fallback(doc, before, queue):
	source, target = before.status, doc.status
	rule = find_rule(source, target)
	actor, actor_type, data = system_actor(doc, source, target)
	if not doc.flags.get("ignore_validate"):
		data["via"] = "unvalidated_save"
	if not (rule and rule.system):
		data["unexpected"] = 1
	data["fallback"] = 1
	# The normal builder, run on a stand-in: the save is over, so timestamps go to the DB.
	stand_in = _StandIn(doc)
	_queue_status_events(stand_in, before, rule, actor=actor, actor_type=actor_type, data=data, reason=None)
	queue.extend(stand_in.flags.get(QUEUE_FLAG) or [])
	updates = {
		f: stand_in.get(f)
		for f in ("ss_closed_at", "ss_reopened_at", "ss_triaged_at")
		if stand_in.get(f) != doc.get(f)
	}
	if updates:
		doc.db_set(updates, update_modified=False)


class _StandIn(frappe._dict):
	"""The few attributes _queue_status_events reads and writes, without touching the doc."""

	def __init__(self, doc):
		super().__init__(
			name=doc.name,
			status=doc.status,
			flags=frappe._dict(),
			ss_triaged_at=doc.ss_triaged_at,
			ss_closed_at=doc.ss_closed_at,
			ss_reopened_at=doc.ss_reopened_at,
		)


def _store_stage(ticket: str, stage: str, current: str | None):
	if stage and stage != current:
		frappe.db.set_value(TICKET, ticket, "ss_stepper_stage", stage, update_modified=False)


# --- assignments (W3, K-8) ------------------------------------------------------------------


def open_assignees(ticket: str, exclude: str | None = None) -> list[str]:
	filters = {
		"reference_type": TICKET,
		"reference_name": ticket,
		"status": ("not in", ("Cancelled", "Closed")),
		"allocated_to": ("is", "set"),
	}
	if exclude:
		filters["name"] = ("!=", exclude)
	return frappe.get_all("ToDo", filters=filters, pluck="allocated_to")


def on_todo_change(todo, method=None):
	"""ToDo on_update / on_trash: one Assignment Changed event per assignment change."""
	if todo.reference_type != TICKET or not todo.reference_name or not todo.allocated_to:
		return
	if not frappe.db.exists(TICKET, todo.reference_name):
		return
	active = todo.status not in ("Cancelled", "Closed")
	if method == "on_trash":
		if not active:
			return
		change = "removed"
	elif todo.is_new() or todo.get_doc_before_save() is None:
		if not active:
			return
		change = "added"
	else:
		was_active = todo.get_doc_before_save().status not in ("Cancelled", "Closed")
		if was_active == active:
			return
		change = "added" if active else "removed"

	ticket = todo.reference_name
	ticket_doc = frappe.get_doc(TICKET, ticket)
	_ensure_created(ticket_doc)
	assignees = open_assignees(ticket, exclude=todo.name if method == "on_trash" else None)
	data = {
		change: [todo.allocated_to],
		"assignees": assignees,
		"via": "rule" if todo.assignment_rule else "user",
		"todo": todo.name,
	}
	if todo.assignment_rule:
		data["assignment_rule"] = todo.assignment_rule
	state = _ticket_state(ticket_doc, assignees=assignees)
	event = {"event_type": "Assignment Changed", "data": data}
	stage = derive_stage(_event_rows(ticket) + [event], state)
	ticket_events.record(
		ticket,
		"Assignment Changed",
		from_value=None if change == "added" else todo.allocated_to,
		to_value=todo.allocated_to if change == "added" else None,
		data=data,
		stage=stage,
		actor_type=_session_actor_type() if not todo.assignment_rule else "System",
		idempotency_key=f"{todo.name}:{todo.status}:{method}:{todo.modified}",
	)
	values = {}
	if change == "added" and not frappe.db.get_value(TICKET, ticket, "ss_assigned_at"):
		values["ss_assigned_at"] = now_datetime()
	if stage != frappe.db.get_value(TICKET, ticket, "ss_stepper_stage"):
		values["ss_stepper_stage"] = stage
	if values:
		frappe.db.set_value(TICKET, ticket, values, update_modified=False)


# --- stepper (Spec 1.3 §7) --------------------------------------------------------------------

STAGES = ("Received", "Triaged", "Routed", "Assigned", "In Progress", "Pending / Review", "Resolved", "Closed")
STATUS_STAGE = {
	IN_PROGRESS: "In Progress",
	REPLIED: "Pending / Review",
	PENDING_INTERNAL: "Pending / Review",
	RESOLVED: "Resolved",
	CLOSED: "Closed",
	CANCELLED: "Closed",
}
RETURN_SOURCES = (REPLIED, PENDING_INTERNAL, RESOLVED, CLOSED, CANCELLED)


def derive_stage(events: list[dict], ticket: dict) -> str | None:
	"""Pure: the stepper stage from the ticket's events (oldest first) and its state.

	`ticket` holds `status`, `agent_group` and `assigned` (an open assignee exists).
	"""
	if not events:
		return None
	status = ticket.get("status")
	if status in STATUS_STAGE:
		return STATUS_STAGE[status]
	# Open / Triaged (or any other open status): highest stage reached since the last
	# Created or Reopened event.
	start = max(
		(i for i, e in enumerate(events) if e.get("event_type") in ("Created", "Reopened")), default=0
	)
	status_changes = [e for e in events[start:] if e.get("event_type") == "Status Changed"]
	every_change = [e for e in events if e.get("event_type") == "Status Changed"]
	last = every_change[-1] if every_change else None
	assigned = bool(ticket.get("assigned"))
	# T6/T10: a customer reply or reopen returns an assigned ticket to work in progress.
	if status == OPEN and last and last.get("from_value") in RETURN_SOURCES and assigned:
		return "In Progress"
	if assigned:
		return "Assigned"
	if ticket.get("agent_group"):
		return "Routed"
	if status == TRIAGED or any(e.get("to_value") == TRIAGED for e in status_changes):
		return "Triaged"
	return "Received"


def _event_rows(ticket: str) -> list[dict]:
	return frappe.get_all(
		"Ticket Event",
		filters={"ticket": ticket},
		fields=["event_type", "from_value", "to_value"],
		order_by="occurred_at asc, creation asc, name asc",
	)


def _ticket_state(doc, assignees: list[str] | None = None) -> dict:
	if assignees is None:
		assignees = open_assignees(doc.name)
	return {"status": doc.status, "agent_group": doc.agent_group, "assigned": bool(assignees)}


def stage_for(ticket: str) -> str | None:
	doc = frappe.get_doc(TICKET, ticket)
	return derive_stage(_event_rows(ticket), _ticket_state(doc))


def rebuild_stages() -> dict:
	"""`bench --site start.erp execute start_support.lifecycle.rebuild_stages`"""
	changed = 0
	tickets = frappe.get_all(TICKET, fields=["name", "ss_stepper_stage"])
	for row in tickets:
		stage = stage_for(row.name)
		if stage != row.ss_stepper_stage:
			frappe.db.set_value(TICKET, row.name, "ss_stepper_stage", stage, update_modified=False)
			changed += 1
	return {"tickets": len(tickets), "changed": changed}


# --- whitelisted actions ---------------------------------------------------------------------


@frappe.whitelist(methods=["POST"])
def change_status(ticket: str, status: str, reason: str | None = None):
	"""A status change with a reason (Pending Internal, Cancelled, reopen). The matrix
	still decides; this only carries the reason the event needs."""
	doc = frappe.get_doc(TICKET, ticket)
	doc.check_permission("write")
	doc.status = status
	doc.flags[REASON_FLAG] = (reason or "").strip()
	doc.save()
	return {"ticket": doc.name, "status": doc.status}


@frappe.whitelist(methods=["POST"])
def reopen_ticket(ticket: str, reason: str):
	"""Internal reopen (Spec 1.3 §6): back to the reopen status, with a reason."""
	if not (reason or "").strip():
		frappe.throw(_("A reason is required to reopen a ticket."))
	doc = frappe.get_doc(TICKET, ticket)
	if _category(doc.status) != "Resolved":
		frappe.throw(_("Only resolved, closed or cancelled tickets can be reopened."))
	return change_status(ticket, doc.ticket_reopen_status, reason)


# --- deletion (K-7, decision T6) ------------------------------------------------------------------


def block_delete(doc):
	if frappe.db.exists("Ticket Event", {"ticket": doc.name}):
		frappe.throw(
			_("Ticket {0} has lifecycle history and cannot be deleted. Cancel or close it instead.").format(
				frappe.bold(doc.name)
			),
			TicketHasEventsError,
			title=_("Not allowed"),
		)


# --- statuses and backfill ------------------------------------------------------------------------


def ensure_statuses():
	"""after_migrate: create the four new statuses when missing. Never renames or deletes."""
	for status in NEW_STATUSES:
		if frappe.db.exists("HD Ticket Status", status["label_agent"]):
			continue
		frappe.get_doc(
			{
				"doctype": "HD Ticket Status",
				**status,
				"order": STATUS_ORDER.index(status["label_agent"]) + 1,
				"different_view": 1 if status["label_customer"] != status["label_agent"] else 0,
				"enabled": 1,
			}
		).insert(ignore_permissions=True)


def set_status_order():
	"""Open, Triaged, In Progress, Replied, Pending Internal, Resolved, Closed, Cancelled.
	Through the document, so Helpdesk's own rules (only order/color on Closed) apply."""
	for index, name in enumerate(STATUS_ORDER, start=1):
		if not frappe.db.exists("HD Ticket Status", name):
			continue
		doc = frappe.get_doc("HD Ticket Status", name)
		if doc.order != index:
			doc.order = index
			doc.save(ignore_permissions=True)


def backfill_created_events() -> dict:
	"""Decision T6b: one Created event (data.backfilled = 1) for every ticket without one."""
	done = frappe.get_all("Ticket Event", filters={"event_type": "Created"}, pluck="ticket")
	tickets = frappe.get_all(
		TICKET,
		filters={"name": ("not in", done or [""])},
		fields=["name", "creation", "owner", "raised_by", "status", "ss_source_channel", "priority", "agent_group", "ss_tenant_id"],
	)  # fmt: skip
	for t in tickets:
		email = t.ss_source_channel == "Email"
		ticket_events.record(
			t.name,
			"Created",
			to_value=t.status,
			data={"backfilled": 1, "channel": t.ss_source_channel, "priority": t.priority,
				  "agent_group": t.agent_group, "tenant": t.ss_tenant_id},  # fmt: skip
			actor=(t.raised_by if email else t.owner) or "Administrator",
			actor_type="Customer" if email else "System",
			occurred_at=t.creation,
			idempotency_key=f"{t.name}:Created:backfill",
		)
		_store_stage(t.name, stage_for(t.name), None)
	return {"backfilled": len(tickets)}


def _category(status: str | None) -> str | None:
	if not status:
		return None
	return frappe.get_cached_value("HD Ticket Status", status, "category")


def _filled(value) -> bool:
	return bool(strip_html(value or "").replace("&nbsp;", "").strip())
