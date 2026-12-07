"""Spec 1.2 permission matrix tests (approved 2026-12-07).

Covers AC-002 (tenant and role scope), AC-008 (internal collaboration never reaches
customers), AC-009 (permlevel-1 fields), AC-013 (attachments follow the record) and
AC-014 (customers stay off the desk), plus gaps G1-G4, decision P7 (internal
addresses) and the Helpdesk permission drift check (R2).

Every check runs as a dedicated user per role; Administrator only builds the data.
Everything runs inside the test transaction and is rolled back after each class; the
1.1 guard makes any COMMIT fail the test.
"""

import json
from types import SimpleNamespace
from unittest.mock import patch

import frappe

from start_support import ticket_events
from start_support.permissions import customer_api
from start_support.permissions.roles import (
	CONSULTANT,
	MANAGEMENT,
	PROJECT_MANAGER,
	SALES,
	SUPPORT_MANAGER,
	TEAM_LEADER,
	TECHNICAL,
)
from start_support.tests.test_data_model import TECH_TEXT, DataModelTestCase

SECRET = "SS-TEST internal note: customer is on the churn list"


class PermissionTestCase(DataModelTestCase):
	"""Builds two customers, three tenants, one user per role and a set of tickets."""

	def setUp(self):
		super().setUp()
		# Each test builds ~16 users inside one uncommitted transaction; Frappe's
		# "60 users a minute" throttle counts them all, so it is switched off here.
		self.enterContext(patch("frappe.core.doctype.user.user.throttle_user_creation"))
		# Internal users: every one is an active HD Agent (Spec 1.2 §3.1).
		self.cs = self.agent("cs", [])
		self.tl = self.agent("tl", [TEAM_LEADER])
		self.tech = self.agent("tech", [TECHNICAL])
		self.bc = self.agent("bc", [CONSULTANT])
		self.pm = self.agent("pm", [PROJECT_MANAGER])
		self.sales = self.agent("sales", [SALES])
		self.mgmt = self.agent("mgmt", [MANAGEMENT])
		self.am = self.agent("am", [SUPPORT_MANAGER])
		self.sysman = self.make_user("sysman", ["System Manager"])  # no HD Agent record

		# Customer A: two active tenants. Customer B: one active tenant.
		self.customer_a, self.hd_a = self.make_customer("A")
		self.customer_b, self.hd_b = self.make_customer("B")
		frappe.db.set_value("Customer", self.customer_b, "account_manager", self.sales)
		self.a1 = self.customer_user("a1", self.hd_a)
		self.a2 = self.customer_user("a2", self.hd_a)
		self.admin_a = self.customer_user("admin-a", self.hd_a, manager=True)
		self.admin_a_none = self.customer_user("admin-a-none", self.hd_a, manager=True)
		self.b1 = self.customer_user("b1", self.hd_b)
		self.admin_b = self.customer_user("admin-b", self.hd_b, manager=True)

		self.t1 = self.make_tenant(self.hd_a, "t1", members=[{"contact": self.contact_of(self.admin_a)}])
		self.t2 = self.make_tenant(self.hd_a, "t2")
		self.t3 = self.make_tenant(self.hd_b, "t3")
		self.project_a = self.make_project(self.customer_a, "PA")
		project = frappe.get_doc("Project", self.project_a)
		# welcome_email_sent: ERPNext would otherwise email the project user on save.
		project.append("users", {"user": self.pm, "welcome_email_sent": 1})
		project.save(ignore_permissions=True)
		self.team = self.make_team([self.tl])

		# Tickets (Administrator creates; raised_by makes them a customer's own).
		self.tA1 = self.ticket(self.a1, self.hd_a, self.t1)
		self.tA2 = self.ticket(self.a2, self.hd_a, self.t2)
		self.tA2_flag = self.ticket(self.a2, self.hd_a, None)
		self.tA_admin_flag = self.ticket(self.admin_a, self.hd_a, None)
		self.tProject = self.ticket(self.a1, self.hd_a, self.t1, ss_project=self.project_a)
		self.tB1 = self.ticket(self.b1, self.hd_b, self.t3)
		self.tTeam = self.ticket(None, None, None, agent_group=self.team)
		self.tAssigned = self.ticket(None, None, None)
		frappe.db.set_value("HD Ticket", self.tAssigned, "_assign", json.dumps([self.tech, self.bc]))
		self.listed = [
			self.tA1, self.tA2, self.tA2_flag, self.tA_admin_flag, self.tProject, self.tB1, self.tTeam, self.tAssigned,
		]  # fmt: skip

	# --- builders ----------------------------------------------------------------------

	def agent(self, label, roles):
		user = self.make_user(label, roles)
		self.make_agent(user)
		return user

	def customer_user(self, label, hd_customer, manager=False):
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
		customer.append("contacts", {"contact_name": contact.name, "is_manager": 1 if manager else 0})
		customer.save(ignore_permissions=True)
		return email

	def contact_of(self, user):
		return frappe.db.get_value("Contact", {"user": user})

	def ticket(self, raised_by, hd_customer, tenant, **fields):
		values = {**fields}
		if raised_by:
			values["raised_by"] = raised_by
		if hd_customer:
			values["customer"] = hd_customer
		name = self.make_ticket(**values).name
		# Place the ticket in its tenant directly: derivation is 1.1's job and is tested there.
		# The project too: 1.4 defaults a customer's only active project (M5), but these
		# scope tests need tProject to be the only ticket on the project.
		frappe.db.set_value(
			"HD Ticket",
			name,
			{
				"ss_tenant_id": tenant,
				"ss_needs_tenant_review": 0 if tenant else 1,
				"ss_project": fields.get("ss_project"),
			},
		)
		return name

	def visible(self, user):
		frappe.set_user(user)
		try:
			names = set(frappe.get_list("HD Ticket", filters={"name": ["in", self.listed]}, pluck="name"))
		finally:
			frappe.set_user("Administrator")
		return names

	def readable(self, user, ticket):
		return bool(frappe.has_permission("HD Ticket", "read", doc=ticket, user=user))


class TestTicketScope(PermissionTestCase):
	"""AC-002: tenant isolation for customers and role scope for internal users."""

	def expected(self):
		everyone = set(self.listed)
		return {
			"cs": everyone,
			"am": everyone,
			"mgmt": everyone,
			"tl": {self.tTeam},
			"tech": {self.tAssigned},
			"bc": {self.tAssigned},
			"pm": {self.tProject},
			"sales": {self.tB1},
			"sysman": set(),
			"a1": {self.tA1, self.tProject},
			"a2": {self.tA2, self.tA2_flag},
			"admin-a": {self.tA1, self.tProject, self.tA_admin_flag},
			"admin-a-none": set(),
			"b1": {self.tB1},
			"admin-b": {self.tB1},
		}

	def users(self):
		return {
			"cs": self.cs, "am": self.am, "mgmt": self.mgmt, "tl": self.tl, "tech": self.tech, "bc": self.bc,
			"pm": self.pm, "sales": self.sales, "sysman": self.sysman, "a1": self.a1, "a2": self.a2,
			"admin-a": self.admin_a, "admin-a-none": self.admin_a_none, "b1": self.b1, "admin-b": self.admin_b,
		}  # fmt: skip

	def test_list_scope_per_role(self):
		expected = self.expected()
		for label, user in self.users().items():
			with self.subTest(role=label):
				self.assertEqual(self.visible(user), expected[label])

	def test_document_scope_matches_list_scope(self):
		expected = self.expected()
		for label, user in self.users().items():
			for ticket in self.listed:
				with self.subTest(role=label, ticket=ticket):
					self.assertEqual(self.readable(user, ticket), ticket in expected[label])

	def test_customer_get_refused_outside_scope(self):
		frappe.set_user(self.admin_a)
		for ticket in (self.tA2, self.tA2_flag, self.tB1):
			with self.subTest(ticket=ticket), self.assertRaises(frappe.PermissionError):
				frappe.client.get("HD Ticket", ticket)
		self.assertEqual(frappe.client.get("HD Ticket", self.tA1)["name"], self.tA1)

	def test_customer_count_and_export_follow_scope(self):
		frappe.set_user(self.admin_a)
		count = frappe.client.get_count("HD Ticket", filters={"name": ["in", self.listed]})
		self.assertEqual(count, 3)

	def test_explicit_membership_moves_admin_to_other_tenant(self):
		tenant = frappe.get_doc("Support Tenant", self.t2)
		tenant.append("members", {"contact": self.contact_of(self.admin_a_none)})
		tenant.save()
		self.assertEqual(self.visible(self.admin_a_none), {self.tA2})

	def test_single_tenant_default_needs_exactly_one_active_tenant(self):
		frappe.db.set_value("Support Tenant", self.t2, "status", "Suspended")
		# Customer A now has one active tenant (T1), so admin_a_none belongs to it (P6).
		self.assertEqual(self.visible(self.admin_a_none), {self.tA1, self.tProject})

	def test_tenant_member_must_belong_to_customer(self):
		tenant = frappe.get_doc("Support Tenant", self.t1)
		tenant.append("members", {"contact": self.contact_of(self.b1)})
		with self.assertRaises(frappe.ValidationError):
			tenant.save()

	def test_read_only_roles_cannot_write(self):
		for user in (self.sales, self.mgmt):
			frappe.set_user(user)
			ticket = self.tB1
			with self.subTest(user=user):
				with self.assertRaises(frappe.PermissionError):
					frappe.client.set_value("HD Ticket", ticket, "priority", "High")
				with self.assertRaises(frappe.PermissionError):
					frappe.client.insert({"doctype": "HD Ticket", "subject": "x", "description": "x"})
				with self.assertRaises(frappe.PermissionError):
					frappe.client.delete("HD Ticket", ticket)
			frappe.set_user("Administrator")

	def test_read_only_roles_can_add_internal_comments(self):
		for user in (self.sales, self.mgmt):
			frappe.set_user(user)
			with self.subTest(user=user):
				name = frappe.get_doc("HD Ticket", self.tB1).new_comment(f"note from {user}")
				self.assertEqual(frappe.db.get_value("Comment", name, "owner"), user)
			frappe.set_user("Administrator")

	def test_scoped_writer_can_write_in_scope_only(self):
		frappe.set_user(self.tech)
		frappe.client.set_value("HD Ticket", self.tAssigned, "priority", "High")
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("HD Ticket", self.tB1, "priority", "High")

	def test_tenant_review_is_agent_manager_only(self):
		from start_support.overrides.hd_ticket import set_ticket_tenant

		for user in (self.cs, self.sysman, self.admin_a):
			frappe.set_user(user)
			with self.subTest(user=user), self.assertRaises(frappe.PermissionError):
				set_ticket_tenant(self.tA2_flag, self.t2, reason="not allowed")
		frappe.set_user(self.am)
		set_ticket_tenant(self.tA2_flag, self.t2, reason="Confirmed with the customer")
		self.assertEqual(frappe.db.get_value("HD Ticket", self.tA2_flag, "ss_tenant_id"), self.t2)

	def test_ticket_event_follows_ticket_scope(self):
		ticket_events.record(self.tB1, "Priority Changed", from_value="Low", to_value="High")
		ticket_events.record(self.tAssigned, "Priority Changed", from_value="Low", to_value="High")
		frappe.set_user(self.tech)
		tickets = set(frappe.get_list("Ticket Event", filters={"ticket": ["in", self.listed]}, pluck="ticket"))
		self.assertEqual(tickets, {self.tAssigned})


class TestRestrictedFieldMatrix(PermissionTestCase):
	"""AC-009 with decision P5: permlevel 1 read+write for Team Leader, Technical and
	Agent Manager; read-only for Management; nobody else."""

	READERS = ("tl", "tech", "am", "mgmt")
	WRITERS = ("tl", "tech", "am")

	def setUp(self):
		super().setUp()
		self.tTech = self.ticket(self.a1, self.hd_a, self.t1)
		frappe.db.set_value(
			"HD Ticket",
			self.tTech,
			{
				"ss_technical_resolution": TECH_TEXT,
				"ss_root_cause": TECH_TEXT,
				# Every scoped internal user is assigned, so scope is not what is tested here.
				"_assign": json.dumps([self.tl, self.tech, self.bc, self.pm, self.sales]),
			},
		)
		self.event = ticket_events.record(
			self.tTech, "Priority Changed", from_value="Low", to_value="High", technical_snapshot=TECH_TEXT
		)
		self.roles = {
			"cs": self.cs, "tl": self.tl, "tech": self.tech, "bc": self.bc, "pm": self.pm, "sales": self.sales,
			"mgmt": self.mgmt, "am": self.am, "sysman-agent": self.sysman_agent(),
		}  # fmt: skip

	def sysman_agent(self):
		user = self.make_user("sysman-agent", ["System Manager"])
		self.make_agent(user)
		return user

	def test_permlevel_1_roles_are_exactly_the_approved_set(self):
		ticket_rows = {
			(p.role, p.read, p.write) for p in frappe.get_meta("HD Ticket").permissions if p.permlevel == 1
		}
		self.assertEqual(
			ticket_rows,
			{(TEAM_LEADER, 1, 1), (TECHNICAL, 1, 1), (SUPPORT_MANAGER, 1, 1), (MANAGEMENT, 1, 0)},
		)
		event_rows = {p.role for p in frappe.get_meta("Ticket Event").permissions if p.permlevel == 1}
		self.assertEqual(event_rows, {TEAM_LEADER, TECHNICAL, SUPPORT_MANAGER, MANAGEMENT})

	def test_internal_read_matrix(self):
		for label, user in self.roles.items():
			frappe.set_user(user)
			with self.subTest(role=label):
				doc = frappe.client.get("HD Ticket", self.tTech)
				rows = frappe.get_list(
					"HD Ticket", filters={"name": self.tTech}, fields=["name", "ss_technical_resolution", "ss_root_cause"]
				)
				event = frappe.client.get("Ticket Event", self.event.name)
				seen = TECH_TEXT in json.dumps([doc, rows, event], default=str)
				self.assertEqual(seen, label in self.READERS)
			frappe.set_user("Administrator")

	def test_internal_write_matrix(self):
		for label, user in self.roles.items():
			frappe.set_user(user)
			new_text = f"updated by {label}"
			with self.subTest(role=label):
				try:
					frappe.client.set_value("HD Ticket", self.tTech, "ss_root_cause", new_text)
				except frappe.PermissionError:
					pass
				stored = frappe.db.get_value("HD Ticket", self.tTech, "ss_root_cause")
				self.assertEqual(stored == new_text, label in self.WRITERS)
			frappe.set_user("Administrator")
			frappe.db.set_value("HD Ticket", self.tTech, "ss_root_cause", TECH_TEXT)

	def test_customers_never_see_restricted_fields(self):
		from helpdesk.helpdesk.doctype.hd_ticket.api import get_one

		for user in (self.a1, self.admin_a):
			frappe.set_user(user)
			with self.subTest(user=user):
				payload = [
					frappe.client.get("HD Ticket", self.tTech),
					get_one(self.tTech),
					customer_api.get_one(self.tTech),
					frappe.get_list("HD Ticket", filters={"name": self.tTech}, fields=["name", "ss_root_cause"]),
				]
				self.assertNotIn(TECH_TEXT, json.dumps(payload, default=str))
				with self.assertRaises(frappe.PermissionError):
					frappe.client.get("Ticket Event", self.event.name)
			frappe.set_user("Administrator")


class TestInternalCollaboration(PermissionTestCase):
	"""AC-008: internal comments and events never reach customer APIs; G3 comment authorship."""

	def setUp(self):
		super().setUp()
		frappe.set_user(self.cs)
		self.comment = frappe.get_doc("HD Ticket", self.tA1).new_comment(SECRET)
		frappe.set_user("Administrator")

	def test_customers_cannot_read_internal_comments(self):
		from helpdesk.overrides.activity import get_activity_timeline

		for user in (self.a1, self.admin_a):
			frappe.set_user(user)
			with self.subTest(user=user):
				payload = [customer_api.get_one(self.tA1)]
				try:
					payload.append(get_activity_timeline("HD Ticket", self.tA1))
				except frappe.PermissionError:
					pass
				try:
					payload.append(frappe.get_list("Comment", filters={"reference_name": self.tA1}, fields=["content"]))
				except frappe.PermissionError:
					pass
				self.assertNotIn(SECRET, json.dumps(payload, default=str))
				with self.assertRaises(frappe.PermissionError):
					frappe.client.get("Comment", self.comment)
				with self.assertRaises(frappe.PermissionError):
					frappe.get_list("Ticket Event", filters={"ticket": self.tA1})
			frappe.set_user("Administrator")

	def test_customers_cannot_add_internal_comments(self):
		frappe.set_user(self.a1)
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc("HD Ticket", self.tA1).new_comment("customer note")
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc(
				{
					"doctype": "Comment",
					"comment_type": "Comment",
					"reference_doctype": "HD Ticket",
					"reference_name": self.tA1,
					"content": "customer note",
				}
			).insert()

	def test_only_author_or_manager_edits_or_deletes_a_comment(self):
		frappe.set_user(self.tech)
		frappe.db.set_value("HD Ticket", self.tA1, "_assign", json.dumps([self.tech]))
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("Comment", self.comment, "content", "rewritten")
		with self.assertRaises(frappe.PermissionError):
			frappe.client.delete("Comment", self.comment)
		# Pinning changes no text and stays open to every agent.
		frappe.client.set_value("Comment", self.comment, "is_pinned", 1)
		frappe.set_user(self.cs)
		frappe.client.set_value("Comment", self.comment, "content", "edited by author")
		frappe.set_user(self.am)
		frappe.client.set_value("Comment", self.comment, "content", "edited by manager")
		frappe.client.delete("Comment", self.comment)
		self.assertFalse(frappe.db.exists("Comment", self.comment))


class TestCustomerAddresses(PermissionTestCase):
	"""Decision P7 (G2, G5): no BCC and no internal-user address in customer responses."""

	def setUp(self):
		super().setUp()
		frappe.db.set_value("HD Ticket", self.tA1, "_assign", json.dumps([self.cs]))
		frappe.db.set_value("HD Ticket", self.tA1, "_seen", json.dumps([self.cs, self.a1]))
		self.communication = frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"communication_medium": "Email",
				"sent_or_received": "Sent",
				"subject": "Re: test",
				"content": "reply",
				"sender": self.cs,
				"recipients": f"{self.a1}, {self.am}",
				"cc": f"{self.a2}, {self.mgmt}",
				"bcc": f"{self.tech}",
				"reference_doctype": "HD Ticket",
				"reference_name": self.tA1,
			}
		).insert(ignore_permissions=True)
		# get_last_communication picks the newest by creation; make ours clearly the
		# newest so no other Communication on the ticket can tie with it.
		frappe.db.set_value(
			"Communication",
			self.communication.name,
			{"owner": self.cs, "creation": frappe.utils.add_to_date(frappe.utils.now_datetime(), minutes=5)},
			update_modified=False,
		)
		self.internal = {self.cs, self.am, self.mgmt, self.tech}

	def assert_no_internal(self, payload):
		text = json.dumps(payload, default=str)
		for address in self.internal:
			self.assertNotIn(address, text)

	def test_last_communication_is_stripped_for_customers(self):
		frappe.set_user(self.a1)
		last = frappe.get_doc("HD Ticket", self.tA1).get_last_communication()
		self.assertEqual(last["name"], self.communication.name)
		self.assertNotIn("bcc", last)
		self.assert_no_internal(last)
		self.assertIn(self.a1, last["recipients"])
		self.assertIn(self.a2, last["cc"])  # customer CC stays (P7, risk R7)

	def test_last_communication_is_complete_for_agents(self):
		frappe.set_user(self.cs)
		last = frappe.get_doc("HD Ticket", self.tA1).get_last_communication()
		self.assertEqual(last.bcc, self.tech)
		self.assertIn(self.am, last.recipients)

	def test_portal_ticket_page_has_no_internal_addresses(self):
		frappe.set_user(self.a1)
		page = customer_api.get_one(self.tA1)
		self.assertNotIn("_assign", page)
		self.assertNotIn("_seen", page)
		self.assert_no_internal(page)

	def test_generic_reads_drop_internal_columns(self):
		frappe.set_user(self.a1)
		doc = customer_api.get(doctype="HD Ticket", name=self.tA1)
		rows = customer_api.get_list(doctype="HD Ticket", fields=["name", "_assign", "_seen"], filters={"name": self.tA1})
		star = customer_api.get_list(doctype="HD Ticket", fields=["*"], filters={"name": self.tA1})
		as_list = customer_api.get_list(
			doctype="HD Ticket", fields=["name", "_assign"], filters={"name": self.tA1}, as_dict=0
		)
		self.assertEqual(as_list, [[self.tA1]])
		for payload in (doc, rows, star):
			self.assert_no_internal(payload)
		with self.assertRaises(frappe.PermissionError):
			customer_api.get_value(doctype="HD Ticket", fieldname="_assign", filters={"name": self.tA1})
		with self.assertRaises(frappe.PermissionError):
			customer_api.get_list(doctype="HD Ticket", filters={"_assign": ["like", f"%{self.cs}%"]})
		with self.assertRaises(frappe.PermissionError):
			customer_api.get_count(doctype="HD Ticket", filters=[["_seen", "like", "%@%"]])

	def test_run_doc_method_response_is_stripped(self):
		frappe.set_user(self.a1)
		frappe.local.response = frappe._dict(docs=[])
		frappe.local.request = SimpleNamespace(method="POST")
		result = customer_api.run_doc_method(method="get_last_communication", dt="HD Ticket", dn=self.tA1)
		self.assert_no_internal([result, frappe.local.response.docs])

	def test_reportview_get_is_stripped(self):
		frappe.set_user(self.a1)
		frappe.local.form_dict = frappe._dict(
			doctype="HD Ticket",
			fields=json.dumps(["`tabHD Ticket`.`name`", "`tabHD Ticket`.`_assign`"]),
			filters=json.dumps([["HD Ticket", "name", "=", self.tA1]]),
		)
		result = customer_api.reportview_get()
		self.assert_no_internal(result)
		frappe.local.form_dict = frappe._dict(
			doctype="HD Ticket", fields=json.dumps(["name"]), filters=json.dumps([["HD Ticket", "_assign", "is", "set"]])
		)
		with self.assertRaises(frappe.PermissionError):
			customer_api.reportview_get()

	def test_export_drops_internal_columns(self):
		frappe.set_user(self.a1)
		frappe.local.form_dict = frappe._dict(
			doctype="Communication", fields=json.dumps(["name", "subject", "bcc", "cc", "recipients", "sender"])
		)
		customer_api._guard_form_dict("Communication", drop_addresses=True)
		self.assertEqual(json.loads(frappe.local.form_dict.fields), ["name", "subject"])

	def test_customer_cannot_write_internal_columns(self):
		frappe.set_user(self.a1)
		with self.assertRaises(frappe.PermissionError):
			customer_api.set_value(doctype="HD Ticket", name=self.tA1, fieldname="_assign", value="[]")
		with self.assertRaises(frappe.PermissionError):
			customer_api.insert(doc={"doctype": "HD Ticket", "subject": "x", "description": "x", "_assign": "[]"})

	def test_agents_pass_through_unchanged(self):
		frappe.set_user(self.cs)
		rows = customer_api.get_list(doctype="HD Ticket", fields=["name", "_assign"], filters={"name": self.tA1})
		self.assertIn(self.cs, rows[0]["_assign"])
		last = frappe.get_doc("HD Ticket", self.tA1).get_last_communication()
		self.assertEqual(last.owner, self.cs)

	def test_overrides_are_registered_and_chain_to_frappe(self):
		for cmd, name in (
			("frappe.client.get", "get"),
			("frappe.client.get_list", "get_list"),
			("frappe.client.get_value", "get_value"),
			("frappe.desk.reportview.get", "reportview_get"),
			("frappe.desk.reportview.export_query", "export_query"),
			("run_doc_method", "run_doc_method"),
			("helpdesk.helpdesk.doctype.hd_ticket.api.get_one", "get_one"),
			("frappe.desk.form.assign_to.add", "assign_to_add"),
		):
			with self.subTest(cmd=cmd):
				self.assertEqual(frappe.override_whitelisted_method(cmd), f"{customer_api.MODULE}.{name}")
				self.assertIsNot(customer_api._previous(cmd, name), getattr(customer_api, name))


class TestAssignmentGuard(PermissionTestCase):
	"""G1: only agents assign tickets."""

	def test_customer_cannot_assign(self):
		frappe.set_user(self.a1)
		with self.assertRaises(frappe.PermissionError):
			frappe.get_doc("HD Ticket", self.tA1).assign_agent(self.cs)
		with self.assertRaises(frappe.PermissionError):
			customer_api.assign_to_add(args={"doctype": "HD Ticket", "name": self.tA1, "assign_to": [self.cs]})
		with self.assertRaises(frappe.PermissionError):
			customer_api.assign_to_add_multiple(
				args={"doctype": "HD Ticket", "name": json.dumps([self.tA1]), "assign_to": [self.cs]}
			)
		self.assertFalse(frappe.db.exists("ToDo", {"reference_name": self.tA1, "allocated_to": self.cs}))

	def test_agent_can_assign(self):
		frappe.set_user(self.cs)
		customer_api.assign_to_add(args={"doctype": "HD Ticket", "name": self.tA1, "assign_to": [self.tech]})
		self.assertTrue(frappe.db.exists("ToDo", {"reference_name": self.tA1, "allocated_to": self.tech}))


class TestAttachments(PermissionTestCase):
	"""AC-013: a file is downloadable only by someone who can read the record it hangs off."""

	def file_row(self, url, doctype, name):
		f = frappe.get_doc(
			{
				"doctype": "File",
				"file_name": url.rsplit("/", 1)[-1],
				"file_url": url,
				"is_private": 1,
				"attached_to_doctype": doctype,
				"attached_to_name": name,
			}
		)
		f.set_new_name()
		f.db_insert()  # no bytes on disk: only the permission rule is under test
		return f

	def downloadable(self, user, url):
		from frappe.core.doctype.file.utils import find_file_by_url

		frappe.set_user(user)
		try:
			return bool(find_file_by_url(url))
		finally:
			frappe.set_user("Administrator")

	def setUp(self):
		super().setUp()
		s = self.suffix
		frappe.set_user(self.cs)
		comment = frappe.get_doc("HD Ticket", self.tA1).new_comment("see file")
		frappe.set_user("Administrator")
		comm = frappe.get_doc(
			{
				"doctype": "Communication",
				"communication_type": "Communication",
				"sent_or_received": "Sent",
				"subject": "x",
				"content": "x",
				"reference_doctype": "HD Ticket",
				"reference_name": self.tA1,
			}
		).insert(ignore_permissions=True)
		self.own = f"/private/files/ss-own-{s}.txt"
		self.other = f"/private/files/ss-other-{s}.txt"
		self.reply = f"/private/files/ss-reply-{s}.txt"
		self.internal = f"/private/files/ss-internal-{s}.txt"
		self.file_row(self.own, "HD Ticket", self.tA1)
		self.file_row(self.other, "HD Ticket", self.tB1)
		# An agent reply's file hangs off both the Communication and the ticket
		# (helpdesk reply_via_agent -> attach_file_with_doc).
		self.file_row(self.reply, "Communication", comm.name)
		self.file_row(self.reply, "HD Ticket", self.tA1)
		self.comm_only = f"/private/files/ss-comm-only-{s}.txt"
		self.file_row(self.comm_only, "Communication", comm.name)
		self.file_row(self.internal, "Comment", comment)

	def test_customer_file_access(self):
		self.assertTrue(self.downloadable(self.a1, self.own))
		self.assertTrue(self.downloadable(self.a1, self.reply))
		self.assertFalse(self.downloadable(self.a1, self.other))
		self.assertFalse(self.downloadable(self.a1, self.internal))
		self.assertFalse(self.downloadable(self.b1, self.own))
		# A file only on an agent's Communication is not the customer's to read: the
		# Communication itself is readable to its owner only (Communication "All" if_owner).
		self.assertFalse(self.downloadable(self.a1, self.comm_only))

	def test_internal_file_access_follows_scope(self):
		self.assertTrue(self.downloadable(self.cs, self.internal))
		self.assertTrue(self.downloadable(self.sales, self.other))  # customer B is theirs
		self.assertFalse(self.downloadable(self.sales, self.own))  # customer A is not

	def test_agent_cannot_attach_a_comment_file_to_a_reply(self):
		from start_support.permissions.file import before_insert

		frappe.set_user(self.cs)
		for doctype in ("Communication", "HD Ticket"):
			row = frappe.get_doc(
				{"doctype": "File", "file_url": self.internal, "attached_to_doctype": doctype, "attached_to_name": "x"}
			)
			with self.subTest(doctype=doctype), self.assertRaises(frappe.PermissionError):
				before_insert(row)
		# Customer uploads are never blocked (identical bytes are de-duplicated by URL).
		frappe.set_user(self.a1)
		before_insert(
			frappe.get_doc(
				{"doctype": "File", "file_url": self.internal, "attached_to_doctype": "HD Ticket", "attached_to_name": "x"}
			)
		)
		self.assertIn(
			"start_support.permissions.file.before_insert", frappe.get_hooks("doc_events")["File"]["before_insert"]
		)


class TestDeskAccess(PermissionTestCase):
	"""AC-014: customer users are Website Users, are refused /desk and can't gain a desk role."""

	def test_customers_are_website_users_and_refused_desk(self):
		from frappe.www.desk import get_context

		for user in (self.a1, self.admin_a, self.b1, self.admin_b):
			user_type = frappe.db.get_value("User", user, "user_type")
			with self.subTest(user=user):
				self.assertEqual(user_type, "Website User")
				frappe.set_user(user)
				frappe.session.data.user_type = user_type
				with self.assertRaises(frappe.PermissionError):
					get_context(frappe._dict())
			frappe.set_user("Administrator")

	def test_internal_users_are_system_users(self):
		for user in (self.cs, self.sales, self.mgmt):
			self.assertEqual(frappe.db.get_value("User", user, "user_type"), "System User")

	def test_customer_cannot_be_given_a_desk_role(self):
		user = frappe.get_doc("User", self.a1)
		user.append("roles", {"role": "Agent"})
		with self.assertRaises(frappe.PermissionError):
			user.save(ignore_permissions=True)
		with self.assertRaises(frappe.PermissionError):
			self.make_agent(self.admin_b)

	def test_block_endpoints_allowlist(self):
		from helpdesk.auth import authenticate

		frappe.set_user(self.a1)

		def check(cmd=None, path=None):
			frappe.local.form_dict = frappe._dict(cmd=cmd) if cmd else frappe._dict()
			request = SimpleNamespace(path=path or f"/api/method/{cmd}")
			with patch.dict(frappe.conf, {"block_endpoints": 1}), patch.object(frappe.local, "request", request, create=True):
				authenticate()

		with self.assertRaises(frappe.PermissionError):
			check(path="/api/resource/HD Ticket")
		with self.assertRaises(frappe.PermissionError):
			check(cmd="frappe.desk.form.assign_to.add")
		check(cmd="frappe.client.get_list")
		check(cmd="helpdesk.helpdesk.doctype.hd_ticket.api.get_one")


class TestPermissionDrift(DataModelTestCase):
	"""R2: Helpdesk's own HD Ticket permissions are fingerprinted."""

	def test_current_helpdesk_permissions_match(self):
		from start_support.setup.permissions import check_helpdesk_perm_drift

		self.assertTrue(check_helpdesk_perm_drift())

	def test_changed_permissions_are_detected(self):
		from start_support.setup.permissions import EXPECTED_HELPDESK_PERMS, PERM_COLUMNS, helpdesk_perm_fingerprint

		rows = frappe.get_all("DocPerm", filters={"parent": "HD Ticket"}, fields=list(PERM_COLUMNS))
		self.assertEqual(helpdesk_perm_fingerprint(rows), EXPECTED_HELPDESK_PERMS)
		rows[0]["write"] = 0 if rows[0]["write"] else 1
		self.assertNotEqual(helpdesk_perm_fingerprint(rows), EXPECTED_HELPDESK_PERMS)

	def test_custom_rows_keep_helpdesk_rows(self):
		roles = {
			(r.role, r.permlevel)
			for r in frappe.get_all("Custom DocPerm", filters={"parent": "HD Ticket"}, fields=["role", "permlevel"])
		}
		for row in (("Agent", 0), ("Agent Manager", 0), ("HD Customer", 0), ("HD Customer Manager", 0)):
			self.assertIn(row, roles)


class TestAutoAssignment(PermissionTestCase):
	"""Assignment Rules still assign tickets that customers raise. They call
	assign_to._add directly, so the G1 guard on the whitelisted assign_to.add (which
	refuses customer callers) is bypassed by design."""

	def tearDown(self):
		# The rule is rolled back with the class, but Frappe caches the rule map in
		# Redis; drop it so no rolled-back rule stays cached (K-9).
		from frappe.cache_manager import clear_doctype_map

		clear_doctype_map("Assignment Rule", "HD Ticket")
		super().tearDown()

	def test_rule_assigns_a_ticket_raised_by_a_customer(self):
		from frappe.cache_manager import clear_doctype_map

		subject = f"SS-AUTO-{self.suffix}"
		rule = frappe.get_doc(
			{
				"doctype": "Assignment Rule",
				"name": f"SS Test Rule {self.suffix}",
				"document_type": "HD Ticket",
				"priority": 10,
				"rule": "Round Robin",
				"assign_condition": f"status == 'Open' and subject == '{subject}'",
				"users": [{"user": self.cs}],
				"assignment_days": [
					{"day": d}
					for d in ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
				],
			}
		).insert(ignore_permissions=True)
		clear_doctype_map("Assignment Rule", "HD Ticket")

		frappe.set_user(self.a1)
		# The manual path is refused for this customer...
		with self.assertRaises(frappe.PermissionError):
			customer_api.assign_to_add(args={"doctype": "HD Ticket", "name": self.tA1, "assign_to": [self.cs]})
		# ...while the rule assigns the ticket they raise.
		ticket = frappe.get_doc({"doctype": "HD Ticket", "subject": subject, "description": "auto"}).insert()
		frappe.set_user("Administrator")

		todo = frappe.get_all(
			"ToDo",
			filters={"reference_type": "HD Ticket", "reference_name": ticket.name, "status": "Open"},
			fields=["allocated_to", "assignment_rule"],
		)
		self.assertEqual([(t.allocated_to, t.assignment_rule) for t in todo], [(self.cs, rule.name)])
		self.assertIn(self.cs, frappe.db.get_value("HD Ticket", ticket.name, "_assign"))


class TestPortalQuickFilters(PermissionTestCase):
	"""1.2 follow-up: the ss_ standard filters are hidden from customers only."""

	def ticket_meta(self, user):
		frappe.set_user(user)
		frappe.local.response = frappe._dict(docs=[])
		customer_api.getdoctype(doctype="HD Ticket")
		meta = next(
			(d if isinstance(d, dict) else d.as_dict())
			for d in frappe.local.response.docs
			if (d.get("name") if isinstance(d, dict) else d.name) == "HD Ticket"
		)
		frappe.set_user("Administrator")
		return {f["fieldname"] for f in meta["fields"] if f.get("in_standard_filter")}

	def test_customers_get_no_ss_standard_filters(self):
		for user in (self.a1, self.admin_a):
			with self.subTest(user=user):
				self.assertFalse({f for f in self.ticket_meta(user) if f.startswith("ss_")})

	def test_agents_keep_ss_standard_filters(self):
		self.assertTrue({"ss_tenant_id", "ss_project", "ss_product", "ss_category"} <= self.ticket_meta(self.cs))
