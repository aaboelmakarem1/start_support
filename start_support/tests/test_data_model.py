"""Spec 1.1 data model tests (approved 2026-12-07 with amendments).

Covers AC-001 (a valid ticket is created and linked), tenant derivation (§3.4),
server-owned fields (R7), the link checks (§3.3), the category depth (S3), Ticket Event
append-only rules and the Tenant Changed event (§4.2, S6), and the permlevel-1 fields
on HD Ticket and Ticket Event (amendment 1).

Everything runs inside the test transaction, which Frappe rolls back after the class.
A guard makes any COMMIT during a test fail instead of persisting test data: committed
Ticket Events could not be cleaned up, because they are append-only by design.
"""

import json

import frappe
from frappe.tests import IntegrationTestCase

from start_support import ticket_events
from start_support.overrides.hd_ticket import set_ticket_tenant
from start_support.start_support.doctype.ticket_event.ticket_event import TicketEventImmutableError

TECH_TEXT = "SS-TEST internal root cause: race in token refresh"


def _no_commit_during_test():
	raise AssertionError("A COMMIT was attempted during a start_support data-model test")


class DataModelTestCase(IntegrationTestCase):
	def setUp(self):
		frappe.set_user("Administrator")
		frappe.db.before_commit.add(_no_commit_during_test)
		self.suffix = frappe.generate_hash(length=6)
		self.company = frappe.get_all("Company", pluck="name", limit=1)[0]

	def tearDown(self):
		frappe.db.before_commit.reset()
		frappe.set_user("Administrator")

	@classmethod
	def tearDownClass(cls):
		# Redis caches are not rolled back with the database. Ticket inserts cache the
		# HD Ticket assignment-rule map; roll back first, then drop that map so no
		# rolled-back rule stays cached on start.erp.
		from frappe.cache_manager import clear_doctype_map

		frappe.db.rollback()
		clear_doctype_map("Assignment Rule", "HD Ticket")
		super().tearDownClass()

	# --- builders ------------------------------------------------------------------

	def make_customer(self, label="A"):
		"""ERPNext Customer; Helpdesk's sync (S1) creates and links the HD Customer."""
		customer = frappe.get_doc(
			{
				"doctype": "Customer",
				"customer_name": f"SS Test {label} {self.suffix}",
				"customer_type": "Company",
			}
		).insert(ignore_permissions=True)
		hd_customer = frappe.db.get_value("HD Customer", {"erpnext_customer": customer.name})
		self.assertTrue(hd_customer, "ERPNext HD Settings sync did not create the HD Customer")
		return customer.name, hd_customer

	def make_project(self, customer, label="P"):
		return (
			frappe.get_doc(
				{
					"doctype": "Project",
					"project_name": f"SS Test {label} {self.suffix}",
					"customer": customer,
					"company": self.company,
				}
			)
			.insert(ignore_permissions=True)
			.name
		)

	def make_product(self, label="Prod", active=1):
		return (
			frappe.get_doc(
				{"doctype": "Support Product", "product_name": f"SS {label} {self.suffix}", "is_active": active}
			)
			.insert()
			.name
		)

	def make_tenant(self, hd_customer, label="t1", status="Active", **kw):
		return (
			frappe.get_doc(
				{
					"doctype": "Support Tenant",
					"tenant_id": f"ss-{label}-{self.suffix}",
					"tenant_name": f"SS Tenant {label}",
					"hd_customer": hd_customer,
					"status": status,
					**kw,
				}
			)
			.insert()
			.name
		)

	def make_category(self, label, parent=None):
		return (
			frappe.get_doc(
				{
					"doctype": "Support Category",
					"category_name": f"SS {label} {self.suffix}",
					"parent_support_category": parent,
				}
			)
			.insert()
			.name
		)

	def make_ticket(self, **fields):
		return frappe.get_doc(
			{"doctype": "HD Ticket", "subject": f"SS test {self.suffix}", "description": "test", **fields}
		).insert(ignore_permissions=True)

	def make_user(self, label, roles):
		email = f"ss-{label}-{self.suffix}@example.com"
		frappe.get_doc(
			{
				"doctype": "User",
				"email": email,
				"first_name": f"SS {label}",
				"send_welcome_email": 0,
				"roles": [{"role": r} for r in roles],
			}
		).insert(ignore_permissions=True)
		return email

	def make_team(self, members):
		"""HD Team rows only. A normal insert also creates an Assignment Rule, which
		Frappe caches in Redis; a rolled-back rule would stay cached and break later
		ticket inserts. The lead-user check only reads HD Team Member rows."""
		team = frappe.get_doc(
			{"doctype": "HD Team", "team_name": f"SS Team {self.suffix}", "users": [{"user": u} for u in members]}
		)
		team.set_new_name()
		team.db_insert()
		for row in team.users:
			row.parent, row.parenttype, row.parentfield = team.name, "HD Team", "users"
			row.set_new_name()
			row.db_insert()
		return team.name

	def make_agent(self, user):
		frappe.get_doc({"doctype": "HD Agent", "user": user, "agent_name": user, "is_active": 1}).insert(
			ignore_permissions=True
		)


class TestTicketDataModel(DataModelTestCase):
	def test_ac001_valid_ticket_created_and_linked(self):
		customer, hd_customer = self.make_customer()
		project = self.make_project(customer)
		product = self.make_product()
		tenant = self.make_tenant(hd_customer, default_project=project, products=[{"product": product}])
		category = self.make_category("Accounting")
		subcategory = self.make_category("Invoicing", parent=category)

		ticket = self.make_ticket(
			customer=hd_customer, ss_product=product, ss_category=category, ss_subcategory=subcategory
		)
		ticket.reload()
		self.assertEqual(ticket.ss_tenant_id, tenant)
		self.assertEqual(ticket.ss_needs_tenant_review, 0)
		self.assertEqual(ticket.ss_project, project)  # defaulted from the tenant
		self.assertEqual(ticket.ss_product, product)
		self.assertEqual((ticket.ss_category, ticket.ss_subcategory), (category, subcategory))
		self.assertEqual(ticket.ss_source_channel, "Agent")

	def test_tenant_zero_active_flags_review(self):
		_, hd_customer = self.make_customer()
		self.make_tenant(hd_customer, status="Suspended")  # suspended does not count
		ticket = self.make_ticket(customer=hd_customer)
		self.assertIsNone(ticket.ss_tenant_id)
		self.assertEqual(ticket.ss_needs_tenant_review, 1)

	def test_tenant_more_than_one_active_flags_review(self):
		_, hd_customer = self.make_customer()
		self.make_tenant(hd_customer, "t1")
		self.make_tenant(hd_customer, "t2")
		ticket = self.make_ticket(customer=hd_customer)
		self.assertIsNone(ticket.ss_tenant_id)
		self.assertEqual(ticket.ss_needs_tenant_review, 1)

	def test_no_customer_no_tenant_no_flag(self):
		ticket = self.make_ticket()
		self.assertIsNone(ticket.ss_tenant_id)
		self.assertEqual(ticket.ss_needs_tenant_review, 0)

	def test_client_cannot_set_server_owned_fields(self):
		_, hd_customer = self.make_customer()
		tenant = self.make_tenant(hd_customer)
		with self.assertRaises(frappe.PermissionError):
			self.make_ticket(customer=hd_customer, ss_tenant_id=tenant)
		ticket = self.make_ticket(customer=hd_customer)
		for fieldname, value in (
			("ss_tenant_id", None),
			("ss_needs_tenant_review", 1),
			("ss_source_channel", "Widget"),
		):
			with self.subTest(fieldname=fieldname), self.assertRaises(frappe.PermissionError):
				frappe.client.set_value("HD Ticket", ticket.name, fieldname, value)
		# Derived fields (1.3 F2): a client value is replaced by the stored one, not refused.
		for fieldname, value in (("ss_stepper_stage", "Closed"), ("ss_assigned_at", "2020-01-01 00:00:00")):
			with self.subTest(fieldname=fieldname):
				stored = frappe.db.get_value("HD Ticket", ticket.name, fieldname)
				frappe.client.set_value("HD Ticket", ticket.name, fieldname, value)
				self.assertEqual(frappe.db.get_value("HD Ticket", ticket.name, fieldname), stored)

	def test_customer_change_rederives_tenant_and_logs_event(self):
		_, hd_a = self.make_customer("A")
		_, hd_b = self.make_customer("B")
		tenant_a = self.make_tenant(hd_a, "a")
		ticket = self.make_ticket(customer=hd_a)
		self.assertEqual(ticket.ss_tenant_id, tenant_a)

		# B has no tenant but requires one (Spec 1.4 M3: the default is "not required").
		frappe.db.set_value("HD Customer", hd_b, "ss_tenant_required", 1)
		ticket.reload()  # Helpdesk updates the ticket after insert
		ticket.customer = hd_b  # B has no tenant
		ticket.save(ignore_permissions=True)
		self.assertIsNone(ticket.ss_tenant_id)
		self.assertEqual(ticket.ss_needs_tenant_review, 1)
		events = frappe.get_all(
			"Ticket Event",
			filters={"ticket": ticket.name, "event_type": "Tenant Changed"},
			fields=["from_value", "to_value", "actor_type", "reason"],
		)
		self.assertEqual(len(events), 1)
		self.assertEqual((events[0].from_value, events[0].to_value), (tenant_a, None))
		self.assertEqual(events[0].actor_type, "System")
		self.assertIn(hd_b, events[0].reason)

	def test_set_ticket_tenant_resolves_review_and_logs_event(self):
		_, hd_customer = self.make_customer()
		t1 = self.make_tenant(hd_customer, "t1")
		self.make_tenant(hd_customer, "t2")
		ticket = self.make_ticket(customer=hd_customer)
		self.assertEqual(ticket.ss_needs_tenant_review, 1)

		with self.assertRaises(frappe.ValidationError):
			set_ticket_tenant(ticket.name, t1, reason="  ")

		_, other_customer = self.make_customer("Other")
		foreign = self.make_tenant(other_customer, "foreign")
		with self.assertRaises(frappe.ValidationError):
			set_ticket_tenant(ticket.name, foreign, reason="wrong customer")

		set_ticket_tenant(ticket.name, t1, reason="Confirmed with the customer")
		ticket.reload()
		self.assertEqual((ticket.ss_tenant_id, ticket.ss_needs_tenant_review), (t1, 0))
		event = frappe.get_all(
			"Ticket Event",
			filters={"ticket": ticket.name, "event_type": "Tenant Changed"},
			fields=["from_value", "to_value", "actor", "actor_type", "reason"],
		)
		self.assertEqual(len(event), 1)
		self.assertEqual(event[0].from_value, None)
		self.assertEqual(event[0].to_value, t1)
		self.assertEqual((event[0].actor, event[0].actor_type), ("Administrator", "User"))
		self.assertEqual(event[0].reason, "Confirmed with the customer")

	def test_set_ticket_tenant_requires_manager_role(self):
		_, hd_customer = self.make_customer()
		t1 = self.make_tenant(hd_customer, "t1")
		self.make_tenant(hd_customer, "t2")
		ticket = self.make_ticket(customer=hd_customer)
		agent = self.make_user("agent", ["Agent"])
		frappe.set_user(agent)
		with self.assertRaises(frappe.PermissionError):
			set_ticket_tenant(ticket.name, t1, reason="not allowed")

	def test_project_must_belong_to_customer(self):
		customer_a, hd_a = self.make_customer("A")
		customer_b, _ = self.make_customer("B")
		project_b = self.make_project(customer_b, "PB")
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(customer=hd_a, ss_project=project_b)
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(ss_project=project_b)  # no customer
		ticket = self.make_ticket(customer=hd_a, ss_project=self.make_project(customer_a, "PA"))
		self.assertTrue(ticket.ss_project)

	def test_product_rules(self):
		_, hd_customer = self.make_customer()
		licensed = self.make_product("Licensed")
		other = self.make_product("Other")
		inactive = self.make_product("Inactive", active=0)
		self.make_tenant(hd_customer, products=[{"product": licensed}])
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(customer=hd_customer, ss_product=inactive)
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(customer=hd_customer, ss_product=other)
		self.assertEqual(self.make_ticket(customer=hd_customer, ss_product=licensed).ss_product, licensed)

	def test_category_rules_on_ticket(self):
		accounting = self.make_category("Accounting")
		invoicing = self.make_category("Invoicing", parent=accounting)
		hr = self.make_category("HR")
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(ss_category=invoicing)  # level 2 as category
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(ss_category=hr, ss_subcategory=invoicing)  # wrong parent
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(ss_subcategory=invoicing)  # no category

	def test_lead_user_rules(self):
		member = self.make_user("lead", ["Agent"])
		outsider = self.make_user("outsider", ["Agent"])
		not_agent = self.make_user("plain", ["Agent"])
		self.make_agent(member)
		self.make_agent(outsider)
		team = self.make_team([member])
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(agent_group=team, ss_lead_user=not_agent)
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(agent_group=team, ss_lead_user=outsider)
		with self.assertRaises(frappe.ValidationError):
			self.make_ticket(ss_lead_user=member)  # no team
		self.assertEqual(self.make_ticket(agent_group=team, ss_lead_user=member).ss_lead_user, member)


class TestSupportCategoryDepth(DataModelTestCase):
	def test_max_depth_two(self):
		level1 = self.make_category("L1")
		level2 = self.make_category("L2", parent=level1)
		self.assertEqual(frappe.db.get_value("Support Category", level1, "is_group"), 1)
		self.assertEqual(frappe.db.get_value("Support Category", level2, "is_group"), 0)
		with self.assertRaises(frappe.ValidationError):
			self.make_category("L3", parent=level2)

	def test_parent_with_children_cannot_move_under_another(self):
		level1 = self.make_category("A")
		self.make_category("A-child", parent=level1)
		other = self.make_category("B")
		doc = frappe.get_doc("Support Category", level1)
		doc.parent_support_category = other
		with self.assertRaises(frappe.ValidationError):
			doc.save()


class TestTicketEventAppendOnly(DataModelTestCase):
	def make_event(self):
		ticket = self.make_ticket()
		return ticket, ticket_events.record(
			ticket.name, "Priority Changed", from_value="Low", to_value="High"
		)

	def test_sequential_names(self):
		ticket, first = self.make_event()
		second = ticket_events.record(ticket.name, "Priority Changed", from_value="High", to_value="Low")
		self.assertEqual(int(second.name), int(first.name) + 1)

	def test_reason_required_and_known_types_only(self):
		ticket = self.make_ticket()
		for event_type in ("Reopened", "Tenant Changed"):
			with self.subTest(event_type=event_type), self.assertRaises(frappe.ValidationError):
				ticket_events.record(ticket.name, event_type)
		with self.assertRaises(frappe.ValidationError):
			ticket_events.record(ticket.name, "Escalated")

	def test_administrator_cannot_edit_or_delete(self):
		_, event = self.make_event()
		doc = frappe.get_doc("Ticket Event", event.name)
		doc.reason = "tampered"
		with self.assertRaises(TicketEventImmutableError):
			doc.save(ignore_permissions=True)
		with self.assertRaises(TicketEventImmutableError):
			frappe.delete_doc("Ticket Event", event.name, ignore_permissions=True)
		with self.assertRaises(TicketEventImmutableError):
			frappe.client.delete("Ticket Event", event.name)
		self.assertTrue(frappe.db.exists("Ticket Event", event.name))

	def test_system_manager_cannot_create_edit_or_delete(self):
		_, event = self.make_event()
		frappe.set_user(self.make_user("sysman", ["System Manager"]))
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("Ticket Event", event.name, "reason", "tampered")
		with self.assertRaises(frappe.PermissionError):
			frappe.client.delete("Ticket Event", event.name)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.insert(
				{"doctype": "Ticket Event", "ticket": event.ticket, "event_type": "Created", "occurred_at": frappe.utils.now()}
			)
		frappe.set_user("Administrator")
		self.assertIsNone(frappe.db.get_value("Ticket Event", event.name, "reason"))


class TestRestrictedFields(DataModelTestCase):
	"""Amendment 1: a user without permlevel-1 access can't read the technical
	resolution on HD Ticket or Ticket Event. Full role matrix in spec 1.2."""

	def setUp(self):
		super().setUp()
		self.ticket = self.make_ticket(ss_technical_resolution=TECH_TEXT, ss_root_cause=TECH_TEXT)
		self.event = ticket_events.record(
			self.ticket.name,
			"Priority Changed",
			from_value="Low",
			to_value="High",
			data={"note": "public"},
			technical_snapshot=TECH_TEXT,
		)
		# Agent + System Manager: broad access at permlevel 0, none at permlevel 1.
		self.reader = self.make_user("reader", ["System Manager", "Agent"])
		self.make_agent(self.reader)

	def test_positive_control_administrator_reads(self):
		self.assertEqual(frappe.db.get_value("HD Ticket", self.ticket.name, "ss_technical_resolution"), TECH_TEXT)
		self.assertEqual(frappe.db.get_value("Ticket Event", self.event.name, "technical_snapshot"), TECH_TEXT)
		self.assertNotIn(TECH_TEXT, self.event.data or "")  # never copied into `data`

	def test_no_customer_role_has_permlevel_1(self):
		# Spec 1.2 grants permlevel 1 to internal roles only; the full matrix is in
		# test_permissions.TestRestrictedFieldMatrix.
		for doctype in ("HD Ticket", "Ticket Event"):
			with self.subTest(doctype=doctype):
				roles = {p.role for p in frappe.get_meta(doctype).permissions if p.permlevel == 1}
				self.assertFalse(roles & {"HD Customer", "HD Customer Manager", "Agent", "Guest", "All"})

	def test_hd_ticket_hides_restricted_fields(self):
		frappe.set_user(self.reader)
		doc = frappe.client.get("HD Ticket", self.ticket.name)
		self.assertNotIn(TECH_TEXT, json.dumps(doc, default=str))

		rows = frappe.get_list(
			"HD Ticket",
			filters={"name": self.ticket.name},
			fields=["name", "ss_technical_resolution", "ss_root_cause"],
		)
		self.assertNotIn(TECH_TEXT, json.dumps(rows, default=str))

		try:
			value = frappe.client.get_value("HD Ticket", "ss_technical_resolution", {"name": self.ticket.name})
		except frappe.PermissionError:
			value = None
		self.assertNotIn(TECH_TEXT, json.dumps(value, default=str))

	def test_helpdesk_ticket_api_hides_restricted_fields(self):
		from helpdesk.helpdesk.doctype.hd_ticket.api import get_one

		frappe.set_user(self.reader)
		self.assertNotIn(TECH_TEXT, json.dumps(get_one(self.ticket.name), default=str))

	def test_ticket_event_hides_snapshot(self):
		frappe.set_user(self.reader)
		doc = frappe.client.get("Ticket Event", self.event.name)
		self.assertEqual(doc["ticket"], self.ticket.name)  # the event itself is readable
		self.assertNotIn(TECH_TEXT, json.dumps(doc, default=str))

		rows = frappe.get_list(
			"Ticket Event", filters={"name": self.event.name}, fields=["name", "technical_snapshot", "data"]
		)
		self.assertEqual(len(rows), 1)
		self.assertNotIn(TECH_TEXT, json.dumps(rows, default=str))
