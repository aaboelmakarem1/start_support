"""Spec 1.3 state machine, lifecycle events and stepper tests (approved 2026-12-07).

Covers the transition matrix (T0-T13, decisions T1-T7), the six event writers (W1-W6),
the reopen policy (§6, AC-018), the stepper derivation (§7) and the delete block (K-7).
Every status change runs as a dedicated user per role through the agent UI's path
(`frappe.client.set_value`, K-3) or through the Helpdesk method a customer uses.
Administrator only builds data, except for its own `delete_ticket`.
Everything is rolled back after each class; the 1.1 guard makes any COMMIT fail.
"""

import json
import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.utils import add_days, now_datetime

from start_support import lifecycle, ticket_events
from start_support.lifecycle import (
	CANCELLED,
	CLOSED,
	IN_PROGRESS,
	OPEN,
	PENDING_INTERNAL,
	REPLIED,
	RESOLVED,
	RULES,
	TRIAGED,
	InvalidTransitionError,
	TicketHasEventsError,
	derive_stage,
)
from start_support.permissions.roles import SALES, SUPPORT_MANAGER, TEAM_LEADER, TECHNICAL
from start_support.tests.test_data_model import DataModelTestCase

ALL_STATUSES = (OPEN, TRIAGED, IN_PROGRESS, REPLIED, PENDING_INTERNAL, RESOLVED, CLOSED, CANCELLED)
RESOLUTION = "<p>Fixed by resetting the cache.</p>"


class LifecycleTestCase(DataModelTestCase):
	def setUp(self):
		super().setUp()
		self.enterContext(patch("frappe.core.doctype.user.user.throttle_user_creation"))
		self.cs = self.agent("cs", [])
		self.tl = self.agent("tl", [TEAM_LEADER])
		self.tech = self.agent("tech", [TECHNICAL])
		self.am = self.agent("am", [SUPPORT_MANAGER])
		self.sales = self.agent("sales", [SALES])
		self.customer, self.hd = self.make_customer("L")
		self.tenant = self.make_tenant(self.hd, "l1")
		self.cust = self.customer_user("cust", self.hd)
		self.team = self.make_team([self.cs, self.tl, self.tech, self.am])
		self.product = self.make_product()
		self.category = self.make_category("Cat")

	# --- builders --------------------------------------------------------------------

	def agent(self, label, roles):
		user = self.make_user(label, roles)
		self.make_agent(user)
		return user

	def customer_user(self, label, hd_customer):
		email = f"ss-{label}-{self.suffix}@example.com"
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"SS {label}",
				"send_welcome_email": 0,
				"user_type": "Website User",
				"roles": [{"role": "HD Customer"}],
			}
		).insert(ignore_permissions=True)
		contact = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": f"SS {label} {self.suffix}",
				"email_ids": [{"email_id": email, "is_primary": 1}],
				"user": email,
			}
		).insert(ignore_permissions=True)
		customer = frappe.get_doc("HD Customer", hd_customer)
		customer.append("contacts", {"contact_name": contact.name})
		customer.save(ignore_permissions=True)
		return email

	def new_ticket(self, status=None, team=True, **fields):
		"""A customer's ticket, classified, in its tenant and (unless `team=False`) in the
		team the team leader leads; `status` placed directly."""
		ticket = self.make_ticket(raised_by=self.cust, customer=self.hd, **fields).name
		values = {
			"agent_group": self.team if team else None,
			"ticket_type": fields.get("ticket_type", "Question"),
			"priority": fields.get("priority") or frappe.db.get_value("HD Ticket", ticket, "priority"),
			"ss_category": self.category,
			"ss_product": self.product,
			"ss_needs_tenant_review": 0,
		}
		if status:
			values["status"] = status
			values["status_category"] = frappe.db.get_value("HD Ticket Status", status, "category")
		frappe.db.set_value("HD Ticket", ticket, values)
		return ticket

	def assign(self, ticket, user=None):
		frappe.db.set_value("HD Ticket", ticket, "agent_group", self.team)
		frappe.desk.form.assign_to.add(
			{"doctype": "HD Ticket", "name": ticket, "assign_to": [user or self.cs]}
		)

	def set_status(self, user, ticket, status):
		frappe.set_user(user)
		try:
			return frappe.client.set_value("HD Ticket", ticket, "status", status)
		finally:
			frappe.set_user("Administrator")

	def as_user(self, user, fn, *args, **kwargs):
		frappe.set_user(user)
		try:
			return fn(*args, **kwargs)
		finally:
			frappe.set_user("Administrator")

	def events(self, ticket, event_type=None):
		filters = {"ticket": ticket}
		if event_type:
			filters["event_type"] = event_type
		return frappe.get_all(
			"Ticket Event",
			filters=filters,
			fields=["name", "event_type", "from_value", "to_value", "reason", "actor", "actor_type", "data",
					"technical_snapshot", "stage"],  # fmt: skip
			order_by="occurred_at asc, creation asc",
		)

	def data(self, event):
		return json.loads(event.data or "{}")

	def stage(self, ticket):
		return frappe.db.get_value("HD Ticket", ticket, "ss_stepper_stage")


class TestStatuses(LifecycleTestCase):
	def test_eight_statuses_with_categories(self):
		expected = {
			OPEN: "Open", TRIAGED: "Open", IN_PROGRESS: "Open", REPLIED: "Paused",
			PENDING_INTERNAL: "Open", RESOLVED: "Resolved", CLOSED: "Resolved", CANCELLED: "Resolved",
		}  # fmt: skip
		rows = frappe.get_all("HD Ticket Status", fields=["name", "category", "label_customer"])
		self.assertEqual({r.name: r.category for r in rows if r.name in expected}, expected)
		labels = {r.name: r.label_customer for r in rows}
		self.assertEqual(labels[TRIAGED], "Open")
		self.assertEqual(labels[PENDING_INTERNAL], "In Progress")

	def test_ensure_statuses_is_idempotent(self):
		before = frappe.db.count("HD Ticket Status")
		lifecycle.ensure_statuses()
		self.assertEqual(frappe.db.count("HD Ticket Status"), before)


class TestCreatedEvent(LifecycleTestCase):
	def test_created_event_on_insert(self):
		ticket = self.new_ticket()
		[created] = self.events(ticket, "Created")
		self.assertEqual(created.to_value, OPEN)
		self.assertEqual(self.data(created)["channel"], "Agent")
		self.assertEqual(self.stage(ticket), "Received")

	def test_portal_ticket_created_by_customer(self):
		frappe.set_user(self.cust)
		doc = frappe.get_doc({"doctype": "HD Ticket", "subject": "portal", "description": "x"}).insert()
		frappe.set_user("Administrator")
		[created] = self.events(doc.name, "Created")
		self.assertEqual((created.actor, created.actor_type), (self.cust, "Customer"))
		self.assertEqual(self.data(created)["channel"], "Portal")


class TestAllowedTransitions(LifecycleTestCase):
	"""Every allowed row, as an allowed role, through frappe.client.set_value (K-3)."""

	def assert_status_event(self, ticket, source, target, user):
		changes = self.events(ticket, "Status Changed")
		self.assertEqual((changes[-1].from_value, changes[-1].to_value), (source, target))
		self.assertEqual(changes[-1].actor, user)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), target)

	def test_t1_triage(self):
		for user in (self.cs, self.tl, self.am):
			with self.subTest(user=user):
				# The team leader sees only their team's tickets; a routed ticket shows Routed.
				routed = user == self.tl
				ticket = self.new_ticket(team=routed)
				self.set_status(user, ticket, TRIAGED)
				self.assert_status_event(ticket, OPEN, TRIAGED, user)
				self.assertTrue(frappe.db.get_value("HD Ticket", ticket, "ss_triaged_at"))
				self.assertEqual(self.stage(ticket), "Routed" if routed else "Triaged")

	def test_t2_in_progress_then_t3_t4_t5(self):
		ticket = self.new_ticket(status=TRIAGED)
		self.assign(ticket, self.tech)  # Technical sees only tickets assigned to them
		self.set_status(self.tech, ticket, IN_PROGRESS)
		self.assert_status_event(ticket, TRIAGED, IN_PROGRESS, self.tech)
		self.assertEqual(self.stage(ticket), "In Progress")

		self.set_status(self.cs, ticket, REPLIED)  # T3
		self.assert_status_event(ticket, IN_PROGRESS, REPLIED, self.cs)
		self.assertEqual(self.stage(ticket), "Pending / Review")

		self.as_user(self.cs, lifecycle.change_status, ticket, PENDING_INTERNAL, "Waiting on dev")  # T4
		last = self.events(ticket, "Status Changed")[-1]
		self.assertEqual((last.to_value, last.reason), (PENDING_INTERNAL, "Waiting on dev"))

		self.set_status(self.tl, ticket, IN_PROGRESS)  # T5
		self.assert_status_event(ticket, PENDING_INTERNAL, IN_PROGRESS, self.tl)

	def test_t7_resolve_writes_resolved_event(self):
		ticket = self.new_ticket(status=IN_PROGRESS)
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", RESOLUTION)
		self.set_status(self.cs, ticket, RESOLVED)
		self.assert_status_event(ticket, IN_PROGRESS, RESOLVED, self.cs)
		self.assertEqual(len(self.events(ticket, "Resolved")), 1)
		self.assertEqual(self.stage(ticket), "Resolved")

	def test_t7_bug_needs_technical_resolution(self):
		ticket = self.new_ticket(status=IN_PROGRESS, ticket_type="Bug")
		self.assign(ticket, self.tech)
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", RESOLUTION)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.tech, ticket, RESOLVED)
		frappe.db.set_value("HD Ticket", ticket, "ss_technical_resolution", "<p>patched</p>")
		self.set_status(self.tech, ticket, RESOLVED)
		self.assert_status_event(ticket, IN_PROGRESS, RESOLVED, self.tech)

	def test_t8_close_resolved_by_agent_and_customer(self):
		for user in (self.cs, self.cust):
			with self.subTest(user=user):
				ticket = self.new_ticket(status=RESOLVED)
				self.set_status(user, ticket, CLOSED)
				last = self.events(ticket, "Status Changed")[-1]
				self.assertEqual((last.from_value, last.to_value, last.actor), (RESOLVED, CLOSED, user))
				self.assertTrue(frappe.db.get_value("HD Ticket", ticket, "ss_closed_at"))
				self.assertEqual(self.stage(ticket), "Closed")

	def test_t9_close_active_by_manager_and_customer(self):
		ticket = self.new_ticket(status=IN_PROGRESS)
		with self.assertRaises(InvalidTransitionError):  # AM must fill the resolution
			self.set_status(self.am, ticket, CLOSED)
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", RESOLUTION)
		self.set_status(self.am, ticket, CLOSED)
		self.assertEqual(self.events(ticket, "Status Changed")[-1].to_value, CLOSED)

		mine = self.new_ticket()
		self.set_status(self.cust, mine, CLOSED)  # portal close of own ticket
		last = self.events(mine, "Status Changed")[-1]
		self.assertEqual((last.to_value, last.actor_type), (CLOSED, "Customer"))

	def test_t11_cancel_and_t12_reopen_cancelled(self):
		ticket = self.new_ticket(status=TRIAGED)
		self.as_user(self.tl, lifecycle.change_status, ticket, CANCELLED, "Duplicate of another ticket")
		self.assertEqual(self.stage(ticket), "Closed")
		self.as_user(self.am, lifecycle.reopen_ticket, ticket, "Not a duplicate after all")
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), OPEN)
		[reopened] = self.events(ticket, "Reopened")
		self.assertEqual((reopened.from_value, reopened.reason), (CANCELLED, "Not a duplicate after all"))

	def test_t13_same_status_is_a_no_op(self):
		ticket = self.new_ticket()
		before = len(self.events(ticket))
		self.set_status(self.cs, ticket, OPEN)
		self.assertEqual(len(self.events(ticket)), before)


class TestRefusedTransitions(LifecycleTestCase):
	def test_every_pair_outside_the_matrix_is_refused(self):
		allowed = {(s, r.target) for r in RULES for s in r.sources}
		ticket = self.new_ticket()
		self.assign(ticket)
		frappe.db.set_value(
			"HD Ticket", ticket, {"resolution_details": RESOLUTION, "ss_technical_resolution": "<p>x</p>"}
		)
		for source in ALL_STATUSES:
			for target in ALL_STATUSES:
				if source == target or (source, target) in allowed:
					continue
				with self.subTest(source=source, target=target):
					frappe.db.set_value(
						"HD Ticket",
						ticket,
						{"status": source, "status_category": frappe.db.get_value("HD Ticket Status", source, "category")},
					)
					count = len(self.events(ticket))
					with self.assertRaises(InvalidTransitionError):
						self.as_user(self.am, lifecycle.change_status, ticket, target, "reason given")
					self.assertEqual(len(self.events(ticket)), count)

	def test_allowed_pair_by_a_role_not_allowed(self):
		cases = (
			(self.cs, TRIAGED, CANCELLED),  # T11 is TL / AM
			(self.tech, OPEN, TRIAGED),  # T1 is CS / TL / AM
			(self.cs, CANCELLED, OPEN),  # T12 is AM
			(self.cust, IN_PROGRESS, RESOLVED),  # T7 is internal
		)
		for user, source, target in cases:
			with self.subTest(user=user, target=target):
				ticket = self.new_ticket(status=source)
				frappe.db.set_value("HD Ticket", ticket, "resolution_details", RESOLUTION)
				if user == self.tech:
					self.assign(ticket, self.tech)  # in scope, so the matrix is what refuses
				expected = frappe.PermissionError if user == self.cust else InvalidTransitionError
				with self.assertRaises(expected):
					self.as_user(user, lifecycle.change_status, ticket, target, "a reason")
				self.assertEqual(self.events(ticket, "Status Changed"), [])

	def test_read_only_role_changes_no_status(self):
		ticket = self.new_ticket()
		with self.assertRaises(frappe.PermissionError):
			self.set_status(self.sales, ticket, TRIAGED)


class TestRequiredFields(LifecycleTestCase):
	def test_triage_needs_classification(self):
		ticket = self.new_ticket()
		frappe.db.set_value("HD Ticket", ticket, "ss_product", None)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, TRIAGED)

	def test_resolve_needs_resolution(self):
		ticket = self.new_ticket(status=IN_PROGRESS)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, RESOLVED)

	def test_reason_required(self):
		cases = ((self.cs, IN_PROGRESS, PENDING_INTERNAL), (self.tl, TRIAGED, CANCELLED), (self.cs, RESOLVED, OPEN))
		for user, source, target in cases:
			with self.subTest(target=target, source=source):
				ticket = self.new_ticket(status=source)
				with self.assertRaises(InvalidTransitionError):
					self.set_status(user, ticket, target)
		with self.assertRaises(frappe.ValidationError):
			self.as_user(self.cs, lifecycle.reopen_ticket, self.new_ticket(status=RESOLVED), " ")

	def test_in_progress_needs_assignee_and_team(self):
		ticket = self.new_ticket(status=TRIAGED)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, IN_PROGRESS)
		frappe.db.set_value("HD Ticket", ticket, "agent_group", self.team)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, IN_PROGRESS)

	def test_t1a_tenant_review_blocks_progress(self):
		ticket = self.new_ticket(status=TRIAGED)
		self.assign(ticket)
		frappe.db.set_value("HD Ticket", ticket, {"ss_needs_tenant_review": 1, "ss_tenant_id": None})
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, IN_PROGRESS)
		from start_support.overrides.hd_ticket import set_ticket_tenant

		self.as_user(self.am, set_ticket_tenant, ticket, self.tenant, "Confirmed with customer")
		self.set_status(self.cs, ticket, IN_PROGRESS)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), IN_PROGRESS)


class TestOtherFieldEvents(LifecycleTestCase):
	def test_priority_and_team_changes(self):
		ticket = self.new_ticket(team=False)
		priorities = frappe.get_all("HD Ticket Priority", pluck="name")
		current = frappe.db.get_value("HD Ticket", ticket, "priority")
		other = next(p for p in priorities if p != current)
		self.as_user(self.cs, frappe.client.set_value, "HD Ticket", ticket, "priority", other)
		[event] = self.events(ticket, "Priority Changed")
		self.assertEqual((event.from_value, event.to_value), (current, other))

		self.as_user(self.cs, frappe.client.set_value, "HD Ticket", ticket, "agent_group", self.team)
		[team] = self.events(ticket, "Assignment Changed")
		self.assertEqual((team.to_value, self.data(team)["kind"]), (self.team, "team"))
		self.assertTrue(frappe.db.get_value("HD Ticket", ticket, "ss_routed_at"))
		self.assertEqual(self.stage(ticket), "Routed")


class TestAssignmentEvents(LifecycleTestCase):
	"""W3 (K-8): assignment never saves the ticket; ToDo hooks catch it."""

	def assignment_events(self, ticket):
		return [e for e in self.events(ticket, "Assignment Changed") if self.data(e).get("kind") != "team"]

	def test_add_remove_and_close(self):
		from helpdesk.api.doc import remove_assignments

		ticket = self.new_ticket(team=False)
		self.as_user(self.cs, frappe.desk.form.assign_to.add, {"doctype": "HD Ticket", "name": ticket, "assign_to": [self.tech]})
		[added] = self.assignment_events(ticket)
		self.assertEqual(self.data(added)["added"], [self.tech])
		self.assertEqual(self.data(added)["via"], "user")
		first = frappe.db.get_value("HD Ticket", ticket, "ss_assigned_at")
		self.assertTrue(first)
		self.assertEqual(self.stage(ticket), "Assigned")

		self.as_user(self.cs, frappe.desk.form.assign_to.add_multiple,
			{"doctype": "HD Ticket", "name": json.dumps([ticket]), "assign_to": [self.tl]})  # fmt: skip
		self.assertEqual(len(self.assignment_events(ticket)), 2)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "ss_assigned_at"), first)

		self.as_user(self.cs, remove_assignments, "HD Ticket", ticket, [self.tech])
		removed = self.assignment_events(ticket)[-1]
		self.assertEqual(self.data(removed)["removed"], [self.tech])
		self.assertEqual(self.data(removed)["assignees"], [self.tl])

		todo = frappe.get_doc("ToDo", {"reference_name": ticket, "allocated_to": self.tl, "status": "Open"})
		todo.status = "Closed"
		todo.save(ignore_permissions=True)
		self.assertEqual(self.data(self.assignment_events(ticket)[-1])["removed"], [self.tl])
		self.assertEqual(self.stage(ticket), "Received")

	def test_hook_fired_twice_writes_one_event(self):
		ticket = self.new_ticket()
		self.assign(ticket)
		todo = frappe.get_doc("ToDo", {"reference_name": ticket, "status": "Open"})
		before = len(self.assignment_events(ticket))
		todo._doc_before_save = None
		lifecycle.on_todo_change(todo, "on_update")
		self.assertEqual(len(self.assignment_events(ticket)), before)

	def test_assignment_rule_auto_assign(self):
		from frappe.cache_manager import clear_doctype_map

		subject = f"SS-LC-AUTO-{self.suffix}"
		rule = frappe.get_doc(
			{
				"doctype": "Assignment Rule",
				"name": f"SS LC Rule {self.suffix}",
				"document_type": "HD Ticket",
				"priority": 10,
				"rule": "Round Robin",
				"assign_condition": f"status == 'Open' and subject == '{subject}'",
				"users": [{"user": self.cs}],
				"assignment_days": [{"day": d} for d in
					("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")],  # fmt: skip
			}
		).insert(ignore_permissions=True)
		clear_doctype_map("Assignment Rule", "HD Ticket")
		try:
			frappe.set_user(self.cust)
			doc = frappe.get_doc({"doctype": "HD Ticket", "subject": subject, "description": "x"}).insert()
			frappe.set_user("Administrator")
			events = self.events(doc.name)
			self.assertEqual([e.event_type for e in events], ["Created", "Assignment Changed"])
			data = self.data(events[1])
			self.assertEqual((data["via"], data["assignment_rule"], events[1].actor_type), ("rule", rule.name, "System"))
			self.assertEqual(self.stage(doc.name), "Assigned")
		finally:
			clear_doctype_map("Assignment Rule", "HD Ticket")


class TestCustomerReplies(LifecycleTestCase):
	"""W4: customer replies through the portal and by email."""

	def portal_reply(self, ticket):
		frappe.set_user(self.cust)
		try:
			frappe.get_doc("HD Ticket", ticket).create_communication_via_contact("<p>still broken</p>")
		finally:
			frappe.set_user("Administrator")

	def test_portal_reply_on_resolved_reopens(self):
		ticket = self.new_ticket(status=RESOLVED)
		frappe.db.set_value(
			"HD Ticket",
			ticket,
			{"resolution_details": RESOLUTION, "ss_technical_resolution": "<p>tech fix</p>", "resolution_date": now_datetime()},
		)
		self.portal_reply(ticket)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), OPEN)
		[reopened] = self.events(ticket, "Reopened")
		self.assertEqual((reopened.actor, reopened.actor_type, reopened.reason), (self.cust, "Customer", "Customer replied"))
		history = self.data(reopened)
		self.assertEqual((history["previous_status"], history["resolution_details"]), (RESOLVED, RESOLUTION))
		self.assertTrue(history["resolution_date"])
		self.assertIn("tech fix", reopened.technical_snapshot)
		self.assertNotIn("tech fix", reopened.data)
		self.assertTrue(frappe.db.get_value("HD Ticket", ticket, "ss_reopened_at"))
		# The snapshot is permlevel 1: CS does not get it, the team leader does.
		got = self.as_user(self.cs, frappe.client.get, "Ticket Event", reopened.name)
		self.assertFalse(got.get("technical_snapshot"))
		got = self.as_user(self.tl, frappe.client.get, "Ticket Event", reopened.name)
		self.assertIn("tech fix", got.get("technical_snapshot"))

	def test_portal_reply_on_replied_is_not_a_reopen(self):
		ticket = self.new_ticket(status=REPLIED)
		self.portal_reply(ticket)
		self.assertEqual(self.events(ticket, "Reopened"), [])
		last = self.events(ticket, "Status Changed")[-1]
		self.assertEqual((last.from_value, last.to_value, last.actor_type), (REPLIED, OPEN, "Customer"))
		self.assertNotIn("unexpected", self.data(last))

	def test_customer_reply_on_an_active_ticket_is_a_normal_transition(self):
		"""T6b (decision 2026-12-07, item 3): Helpdesk returns any replied-to ticket to the
		reopen status; recorded as a normal Status Changed event by the customer."""
		for source in (TRIAGED, IN_PROGRESS, PENDING_INTERNAL):
			with self.subTest(source=source):
				ticket = self.new_ticket(status=source)
				# Error Logs are written outside the test transaction, so the call is patched.
				with patch("frappe.log_error") as log_error:
					self.portal_reply(ticket)
				self.assertEqual(log_error.call_count, 0)
				last = self.events(ticket, "Status Changed")[-1]
				self.assertEqual((last.from_value, last.to_value), (source, OPEN))
				self.assertEqual((last.actor, last.actor_type), (self.cust, "Customer"))
				self.assertNotIn("unexpected", self.data(last))
				self.assertEqual(self.events(ticket, "Reopened"), [])

	def test_unlisted_server_path_is_still_logged(self):
		"""Decision T4 still holds for pairs outside the matrix."""
		ticket = self.new_ticket(status=CANCELLED)
		with patch("frappe.log_error") as log_error:
			self.portal_reply(ticket)  # Cancelled -> Open by a customer is not in the matrix
		self.assertEqual(log_error.call_count, 1)
		last = self.events(ticket, "Status Changed")[-1]
		self.assertEqual(self.data(last)["unexpected"], 1)

	def test_incoming_email_on_closed_reopens(self):
		ticket = self.new_ticket(status=CLOSED)
		frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"communication_medium": "Email",
				"sent_or_received": "Received",
				"subject": "Re: test",
				"sender": self.cust,
				"content": "<p>again</p>",
				"reference_doctype": "HD Ticket",
				"reference_name": ticket,
			}
		).insert(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), OPEN)
		[reopened] = self.events(ticket, "Reopened")
		self.assertEqual((reopened.actor, reopened.actor_type), (self.cust, "Customer"))
		self.assertEqual(self.data(reopened)["via"], "email")


class TestServerPaths(LifecycleTestCase):
	def test_auto_close_is_recorded_by_the_fallback(self):
		"""W5: the scheduler saves with ignore_validate; on_update still records it."""
		from helpdesk.helpdesk.doctype.hd_ticket.hd_ticket import close_tickets_after_n_days

		ticket = self.new_ticket(status=REPLIED)
		frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"communication_medium": "Email",
				"sent_or_received": "Sent",
				"subject": "old",
				"content": "old",
				"reference_doctype": "HD Ticket",
				"reference_name": ticket,
			}
		).insert(ignore_permissions=True)
		frappe.db.set_value("Communication", {"reference_name": ticket}, "communication_date", add_days(now_datetime(), -30))
		for key, value in (("auto_close_tickets", 1), ("auto_close_status", REPLIED), ("auto_close_after_days", 7)):
			frappe.db.set_single_value("HD Settings", key, value)
		with patch.object(frappe.db, "commit"):
			close_tickets_after_n_days()
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), CLOSED)
		last = self.events(ticket, "Status Changed")[-1]
		self.assertEqual((last.from_value, last.to_value, last.actor_type), (REPLIED, CLOSED, "System"))
		self.assertEqual(self.data(last)["via"], "auto_close")
		self.assertNotIn("unexpected", self.data(last))
		self.assertTrue(frappe.db.get_value("HD Ticket", ticket, "ss_closed_at"))

	def test_merge_closes_the_source(self):
		source = self.new_ticket(status=IN_PROGRESS)
		target = self.new_ticket()
		doc = frappe.get_doc("HD Ticket", source)
		frappe.set_user(self.am)
		try:
			# The save Helpdesk's merge_ticket makes (api.py:303-309); its reply email is not needed here.
			doc.status = CLOSED
			doc.is_merged = 1
			doc.merged_with = target
			doc.flags.ignore_permlevel_for_fields = ["is_merged", "merged_with"]
			doc.save()
		finally:
			frappe.set_user("Administrator")
		last = self.events(source, "Status Changed")[-1]
		self.assertEqual((last.to_value, self.data(last)["merged_with"]), (CLOSED, target))
		self.assertNotIn("unexpected", self.data(last))


class TestReopenHistory(LifecycleTestCase):
	def test_resolve_reopen_resolve_keeps_both_resolutions(self):
		ticket = self.new_ticket(status=IN_PROGRESS)
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", "<p>first fix</p>")
		self.set_status(self.cs, ticket, RESOLVED)
		self.as_user(self.cs, lifecycle.reopen_ticket, ticket, "Customer says it is back")
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", "<p>second fix</p>")
		self.set_status(self.cs, ticket, RESOLVED)
		self.assertEqual(len(self.events(ticket, "Resolved")), 2)
		[reopened] = self.events(ticket, "Reopened")
		self.assertEqual(reopened.actor, self.cs)
		self.assertEqual(self.data(reopened)["resolution_details"], "<p>first fix</p>")

	def test_plain_status_change_from_resolved_needs_a_reason(self):
		ticket = self.new_ticket(status=RESOLVED)
		with self.assertRaises(InvalidTransitionError):
			self.set_status(self.cs, ticket, OPEN)


class TestAgentScreenResolve(LifecycleTestCase):
	"""Decision 2026-12-07, item 2: agents resolve from the agent screen."""

	def layout(self, user):
		from helpdesk.helpdesk.doctype.hd_ticket.api import get_ticket_customizations

		return [f["fieldname"] for f in self.as_user(user, get_ticket_customizations)["fields"]]

	def test_resolution_fields_on_the_agent_screen(self):
		self.assertIn("resolution_details", self.layout(self.cs))
		self.assertNotIn("ss_technical_resolution", self.layout(self.cs))  # no permlevel 1
		for user in (self.tl, self.am):
			with self.subTest(user=user):
				self.assertIn("ss_technical_resolution", self.layout(user))

	def test_agent_resolves_with_the_screen_calls(self):
		"""The agent screen saves one field at a time (frappe.client.set_value, K-3)."""
		ticket = self.new_ticket(status=IN_PROGRESS)
		frappe.set_user(self.cs)
		try:
			frappe.client.set_value("HD Ticket", ticket, "resolution_details", "Restarted the sync job")
			frappe.client.set_value("HD Ticket", ticket, "status", RESOLVED)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket, "status"), RESOLVED)
		self.assertEqual(len(self.events(ticket, "Resolved")), 1)

	def test_customer_never_gets_the_resolution_rows(self):
		from start_support.setup.install import AGENT_TEMPLATE_FIELDS

		self.assertIn("resolution_details", AGENT_TEMPLATE_FIELDS)
		rows = frappe.get_all(
			"HD Ticket Template Field",
			filters={"parent": "Default", "fieldname": ["in", ["resolution_details", "ss_technical_resolution"]]},
			pluck="visible_to",
		)
		self.assertEqual(rows, ["Agents", "Agents"])


class TestStaleSave(LifecycleTestCase):
	"""1.3 finding F2 (item 5): a whole-document save of a ticket loaded before an
	assignment. Assignment writes ss_stepper_stage / ss_assigned_at without changing
	`modified`, so the stale copy still passes Frappe's timestamp check."""

	def test_form_opened_before_an_assignment_can_still_be_saved(self):
		from frappe.desk.form.save import savedocs

		ticket = self.new_ticket(team=False)
		form = self.as_user(self.cs, lambda: frappe.get_doc("HD Ticket", ticket).as_dict())
		self.as_user(self.am, frappe.desk.form.assign_to.add, {"doctype": "HD Ticket", "name": ticket, "assign_to": [self.cs]})
		self.assertEqual(self.stage(ticket), "Assigned")
		self.assertNotEqual(form["ss_stepper_stage"], "Assigned")

		form["ss_impact"] = "High"
		self.as_user(self.cs, savedocs, json.dumps(form, default=str), "Save")
		values = frappe.db.get_value("HD Ticket", ticket, ["ss_impact", "ss_stepper_stage", "ss_assigned_at"], as_dict=True)
		self.assertEqual(values.ss_impact, "High")
		self.assertEqual(values.ss_stepper_stage, "Assigned")  # the server's value is kept
		self.assertTrue(values.ss_assigned_at)


class TestStepper(LifecycleTestCase):
	def test_derive_stage_table(self):
		created = {"event_type": "Created", "to_value": OPEN}
		cases = (
			([created], {"status": OPEN}, "Received"),
			([created, {"event_type": "Status Changed", "from_value": OPEN, "to_value": TRIAGED}], {"status": TRIAGED}, "Triaged"),
			([created], {"status": OPEN, "agent_group": "T"}, "Routed"),
			([created], {"status": TRIAGED, "agent_group": "T", "assigned": True}, "Assigned"),
			([created], {"status": IN_PROGRESS}, "In Progress"),
			([created], {"status": REPLIED}, "Pending / Review"),
			([created], {"status": PENDING_INTERNAL}, "Pending / Review"),
			([created], {"status": RESOLVED}, "Resolved"),
			([created], {"status": CLOSED}, "Closed"),
			([created], {"status": CANCELLED}, "Closed"),
			([], {"status": OPEN}, None),
		)  # fmt: skip
		for events, ticket, expected in cases:
			with self.subTest(ticket=ticket, expected=expected):
				self.assertEqual(derive_stage(events, ticket), expected)

	def test_reopen_restarts_from_the_reopened_position(self):
		created = {"event_type": "Created", "to_value": OPEN}
		triaged = {"event_type": "Status Changed", "from_value": OPEN, "to_value": TRIAGED}
		resolved = {"event_type": "Status Changed", "from_value": TRIAGED, "to_value": RESOLVED}
		reopen = {"event_type": "Status Changed", "from_value": RESOLVED, "to_value": OPEN}
		reopened = {"event_type": "Reopened", "from_value": RESOLVED, "to_value": OPEN}
		events = [created, triaged, resolved, reopen, reopened]
		self.assertEqual(derive_stage(events, {"status": OPEN}), "Received")  # Triaged is history
		self.assertEqual(derive_stage(events, {"status": OPEN, "assigned": True}), "In Progress")

	def test_stored_stage_matches_rebuild(self):
		ticket = self.new_ticket(status=TRIAGED)
		self.assign(ticket)
		self.set_status(self.cs, ticket, IN_PROGRESS)
		stored = self.stage(ticket)
		frappe.db.set_value("HD Ticket", ticket, "ss_stepper_stage", None, update_modified=False)
		lifecycle.rebuild_stages()
		self.assertEqual(self.stage(ticket), stored)
		self.assertEqual(stored, "In Progress")


class TestIdempotency(LifecycleTestCase):
	def test_same_key_writes_once(self):
		ticket = self.new_ticket()
		key = f"{ticket}:test:{self.suffix}"
		first = ticket_events.record(ticket, "Priority Changed", to_value="High", idempotency_key=key)
		second = ticket_events.record(ticket, "Priority Changed", to_value="High", idempotency_key=key)
		self.assertTrue(first)
		self.assertIsNone(second)
		self.assertEqual(frappe.db.count("Ticket Event", {"idempotency_key": key}), 1)


class TestDeleteBlock(LifecycleTestCase):
	"""K-7 (decision T6): a ticket with events cannot be deleted by anyone."""

	def test_agent_manager_cannot_delete(self):
		ticket = self.new_ticket()
		with self.assertRaises(TicketHasEventsError):
			self.as_user(self.am, frappe.client.delete, "HD Ticket", ticket)
		self.assertTrue(frappe.db.exists("HD Ticket", ticket))

	def test_administrator_force_delete_is_blocked(self):
		from helpdesk.api.ticket import delete_ticket

		ticket = self.new_ticket()
		with self.assertRaises(TicketHasEventsError):
			delete_ticket(ticket)
		self.assertTrue(frappe.db.exists("HD Ticket", ticket))
		self.assertTrue(frappe.db.exists("Ticket Event", {"ticket": ticket}))

	def test_ticket_without_events_can_be_deleted(self):
		"""Pre-1.3 data, simulated: the events are removed inside the rolled-back test."""
		from helpdesk.api.ticket import delete_ticket

		ticket = self.new_ticket()
		frappe.db.delete("Ticket Event", {"ticket": ticket})
		delete_ticket(ticket)
		self.assertFalse(frappe.db.exists("HD Ticket", ticket))


class TestBackfill(LifecycleTestCase):
	def test_backfill_writes_one_created_event_once(self):
		ticket = self.new_ticket()
		frappe.db.delete("Ticket Event", {"ticket": ticket})
		lifecycle.backfill_created_events()
		lifecycle.backfill_created_events()
		[created] = self.events(ticket, "Created")
		self.assertEqual(self.data(created)["backfilled"], 1)
		self.assertEqual(
			str(frappe.db.get_value("Ticket Event", created.name, "occurred_at")),
			str(frappe.db.get_value("HD Ticket", ticket, "creation")),
		)


class TestHelpdeskDirectWrites(DataModelTestCase):
	"""W6 (static): Helpdesk's db.set_value / db_set never write a lifecycle field of HD Ticket.

	Every `frappe.db.set_value(...)` naming "HD Ticket" and every `.db_set(...)` in
	Helpdesk's code (tests and patches excluded) is read; none may name status, priority
	or agent_group. A Helpdesk upgrade that adds such a write fails this test (risk L2).
	"""

	LIFECYCLE_FIELDS = ("status", "priority", "agent_group")

	def test_no_direct_lifecycle_writes(self):
		root = Path(frappe.get_app_path("helpdesk"))
		offenders, seen = [], 0
		pattern = re.compile(r"frappe\.db\.set_value\(|\.db_set\(")
		for path in sorted(root.rglob("*.py")):
			rel = str(path.relative_to(root))
			if "/tests/" in f"/{rel}" or path.name.startswith("test_") or rel.startswith("patches/"):
				continue
			text = path.read_text()
			for match in pattern.finditer(text):
				call = _call_text(text, match.end() - 1)
				if match.group(0).startswith("frappe.db") and "HD Ticket" not in call:
					continue
				seen += 1
				for fieldname in self.LIFECYCLE_FIELDS:
					if re.search(rf"[\"']{fieldname}[\"']", call):
						line = text.count("\n", 0, match.start()) + 1
						offenders.append(f"{rel}:{line} {fieldname}")
		self.assertGreater(seen, 0)
		self.assertEqual(offenders, [])


def _call_text(text: str, open_paren: int) -> str:
	depth = 0
	for i in range(open_paren, len(text)):
		if text[i] == "(":
			depth += 1
		elif text[i] == ")":
			depth -= 1
			if depth == 0:
				return text[open_paren : i + 1]
	return text[open_paren:]


class TestProjectPicker(LifecycleTestCase):
	"""1.3 acceptance item 8: agents pick a project without ERPNext Project read."""

	def setUp(self):
		super().setUp()
		self.enterContext(patch("frappe.core.doctype.user.user.throttle_user_creation"))
		self.project = self.make_project(self.customer, "Active")
		self.closed = self.make_project(self.customer, "Done")
		frappe.db.set_value("Project", self.closed, "status", "Completed")
		other_customer, _ = self.make_customer("Other")
		self.foreign = self.make_project(other_customer, "Foreign")
		self.ticket = self.new_ticket()

	def search(self, user, page):
		from start_support.permissions import project_link

		request = frappe._dict(headers={"Referer": f"http://start.erp:8000{page}"})
		with patch.object(frappe.local, "request", request, create=True):
			return self.as_user(user, project_link.search_link, "Project", "")

	def test_agent_sees_only_active_projects_of_the_ticket_customer(self):
		for page in (f"/helpdesk/tickets/{self.ticket}", f"/app/hd-ticket/{self.ticket}"):
			with self.subTest(page=page):
				rows = self.search(self.cs, page)
				self.assertEqual([r["value"] for r in rows], [self.project])
				self.assertEqual(set(rows[0]), {"value", "description"})

	def test_no_ticket_context_returns_nothing(self):
		self.assertEqual(self.search(self.cs, "/helpdesk/tickets/new"), [])
		self.assertEqual(self.search(self.cs, "/helpdesk/tickets"), [])

	def test_ticket_the_agent_cannot_read_returns_nothing(self):
		self.assertEqual(self.search(self.tech, f"/helpdesk/tickets/{self.ticket}"), [])

	def test_agent_can_pick_the_project_but_cannot_read_project_fields(self):
		frappe.set_user(self.cs)
		try:
			frappe.client.set_value("HD Ticket", self.ticket, "ss_project", self.project)
			with self.assertRaises(frappe.PermissionError):
				frappe.client.get("Project", self.project)
			with self.assertRaises(frappe.PermissionError):
				frappe.client.get_value("Project", "customer", {"name": self.project})
			self.assertFalse(frappe.has_permission("Project", "read"))
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("HD Ticket", self.ticket, "ss_project"), self.project)

	def test_users_with_project_read_get_the_normal_search(self):
		from start_support.permissions import project_link

		with patch.object(project_link, "_previous", return_value=lambda *a, **k: ["normal"]):
			self.assertEqual(project_link.search_link("Project", ""), ["normal"])  # Administrator
