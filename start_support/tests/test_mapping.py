"""Spec 1.4 customer, tenant and project mapping tests (approved 2026-12-07).

Covers the backfill command (M1, dry run first), contacts as members (M2), "Tenant
required" (M3), the tenant from the contact (M4), the project default (M5) and the 1.1
rules 1.4 keeps (R7). Rolled back after each class; the 1.1 guard makes any COMMIT fail.
"""

from unittest.mock import patch

import frappe

from start_support import mapping
from start_support.lifecycle import RESOLVED
from start_support.overrides.hd_ticket import set_ticket_tenant
from start_support.permissions.roles import SUPPORT_MANAGER
from start_support.tests.test_data_model import DataModelTestCase


class MappingTestCase(DataModelTestCase):
	def setUp(self):
		super().setUp()
		self.enterContext(patch("frappe.core.doctype.user.user.throttle_user_creation"))

	def erp_customer_without_hd(self, label, contacts=1):
		"""An ERPNext Customer as the seeded ones are: no HD Customer, linked contacts."""
		customer = frappe.get_doc(
			{"doctype": "Customer", "customer_name": f"SS Seed {label} {self.suffix}", "customer_type": "Company"}
		)
		customer.flags.ignore_erpnext_sync = True  # as before S1: no HD Customer
		customer.insert(ignore_permissions=True)
		made = [self.contact(f"{label}{i}", customer.name) for i in range(contacts)]
		return customer.name, made

	def contact(self, label, customer=None, user=None):
		doc = frappe.get_doc(
			{
				"doctype": "Contact",
				"first_name": f"SS {label} {self.suffix}",
				"email_ids": [{"email_id": f"ss-{label}-{self.suffix}@example.com", "is_primary": 1}],
				"user": user,
				"links": [{"link_doctype": "Customer", "link_name": customer}] if customer else [],
			}
		)
		doc.insert(ignore_permissions=True)
		return doc.name

	def counts(self):
		return {dt: frappe.db.count(dt) for dt in ("HD Customer", "HD Customer Member", "Customer", "Support Tenant")}


class TestBackfill(MappingTestCase):
	def test_dry_run_reports_and_writes_nothing(self):
		customer, contacts = self.erp_customer_without_hd("A", contacts=2)
		before = self.counts()
		plan = mapping.backfill_customers()
		self.assertEqual(self.counts(), before)
		row = next(r for r in plan["customers"] if r["customer"] == customer)
		self.assertEqual(sorted(row["contacts"]), sorted(contacts))
		self.assertEqual(plan["totals"]["erpnext_customers_to_create"], 0)
		self.assertEqual(plan["blockers"], [])

	def test_real_run_links_adds_members_and_is_idempotent(self):
		customer, contacts = self.erp_customer_without_hd("B", contacts=2)
		erp_before = frappe.db.count("Customer")
		mapping.backfill_customers(dry_run=0)
		hd = frappe.db.get_value("Customer", customer, "hd_customer")
		self.assertEqual(hd, customer)
		self.assertEqual(frappe.db.get_value("HD Customer", hd, "erpnext_customer"), customer)
		members = frappe.get_all("HD Customer Member", filters={"parent": hd}, fields=["contact_name", "is_manager"])
		self.assertEqual(sorted(m.contact_name for m in members), sorted(contacts))
		self.assertEqual({m.is_manager for m in members}, {0})
		self.assertEqual(frappe.db.get_value("HD Customer", hd, "ss_tenant_required"), 0)
		self.assertEqual(frappe.db.count("Customer"), erp_before)  # no ERPNext Customer created

		before = self.counts()
		plan = mapping.backfill_customers(dry_run=0)
		self.assertEqual(plan["totals"]["hd_customers_to_create"], 0)
		self.assertEqual(self.counts(), before)

	def test_contact_of_an_internal_user_is_not_made_a_member(self):
		user = self.make_user("internal", ["System Manager"])
		customer, _ = self.erp_customer_without_hd("E", contacts=0)
		self.contact("E-int", customer, user=user)
		plan = mapping.backfill_customers()
		row = next(r for r in plan["customers"] if r["customer"] == customer)
		self.assertEqual([s["reason"] for s in row["contacts_skipped"]], ["internal user"])

	def test_email_ticket_from_a_backfilled_contact_gets_the_customer(self):
		customer, [contact] = self.erp_customer_without_hd("F")
		mapping.backfill_customers(dry_run=0)
		email = frappe.db.get_value("Contact", contact, "email_id")
		ticket = self.make_ticket(raised_by=email)
		self.assertEqual(ticket.contact, contact)
		self.assertEqual(ticket.customer, customer)


class TestBackfillCollision(MappingTestCase):
	"""Own class: data is rolled back per class, and the collision would block the others."""

	def test_collision_refuses_the_whole_run(self):
		customer, _ = self.erp_customer_without_hd("C")
		other, _ = self.erp_customer_without_hd("D")
		clash = frappe.get_doc({"doctype": "HD Customer", "customer_name": customer})
		clash.flags.ignore_erpnext_sync = True
		clash.insert(ignore_permissions=True)
		before = self.counts()
		self.assertTrue(mapping.backfill_customers()["blockers"])
		with self.assertRaises(frappe.ValidationError):
			mapping.backfill_customers(dry_run=0)
		self.assertEqual(self.counts(), before)
		self.assertFalse(frappe.db.get_value("Customer", other, "hd_customer"))


class TestTenantRequired(MappingTestCase):
	def setUp(self):
		super().setUp()
		self.customer, self.hd = self.make_customer("TR")
		self.manager = self.make_user("mgr", [SUPPORT_MANAGER])
		self.agent = self.make_user("agent", ["Agent"])

	def test_default_no_and_ticket_not_flagged(self):
		self.assertEqual(frappe.db.get_value("HD Customer", self.hd, "ss_tenant_required"), 0)
		ticket = self.make_ticket(customer=self.hd)
		self.assertIsNone(ticket.ss_tenant_id)
		self.assertEqual(ticket.ss_needs_tenant_review, 0)

	def test_no_tenant_ticket_can_progress(self):
		"""T1a (1.3) is not triggered for a customer that needs no tenant."""
		ticket = self.make_ticket(customer=self.hd, ticket_type="Question")
		doc = frappe.get_doc("HD Ticket", ticket.name)
		doc.resolution_details = "<p>done</p>"
		doc.status = RESOLVED
		doc.save()
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket.name, "status"), RESOLVED)

	def test_first_tenant_switches_it_on_and_flags_apply(self):
		self.make_tenant(self.hd, "s", status="Suspended")
		self.assertEqual(frappe.db.get_value("HD Customer", self.hd, "ss_tenant_required"), 1)
		ticket = self.make_ticket(customer=self.hd)
		self.assertEqual(ticket.ss_needs_tenant_review, 1)  # no active tenant

	def test_only_support_manager_turns_it_off(self):
		self.make_tenant(self.hd, "x")
		frappe.set_user(self.agent)
		try:
			doc = frappe.get_doc("HD Customer", self.hd)
			doc.ss_tenant_required = 0
			with self.assertRaises(frappe.PermissionError):
				doc.save(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		frappe.set_user(self.manager)
		try:
			doc = frappe.get_doc("HD Customer", self.hd)
			doc.ss_tenant_required = 0
			doc.save(ignore_permissions=True)
		finally:
			frappe.set_user("Administrator")
		self.assertEqual(frappe.db.get_value("HD Customer", self.hd, "ss_tenant_required"), 0)

	def test_customer_with_a_tenant_is_checked_even_if_turned_off(self):
		tenant = self.make_tenant(self.hd, "y")
		frappe.db.set_value("HD Customer", self.hd, "ss_tenant_required", 0)
		ticket = self.make_ticket(customer=self.hd)
		self.assertEqual(ticket.ss_tenant_id, tenant)


class TestTenantFromContact(MappingTestCase):
	def setUp(self):
		super().setUp()
		self.customer, self.hd = self.make_customer("TC")
		self.c1 = self.member_contact("c1")
		self.c2 = self.member_contact("c2")
		self.c3 = self.member_contact("c3")
		self.t1 = self.make_tenant(self.hd, "t1", members=[{"contact": self.c1}, {"contact": self.c3}])
		self.t2 = self.make_tenant(self.hd, "t2", members=[{"contact": self.c3}])

	def member_contact(self, label):
		contact = self.contact(label)
		doc = frappe.get_doc("HD Customer", self.hd)
		doc.append("contacts", {"contact_name": contact})
		doc.save(ignore_permissions=True)
		return contact

	def test_contact_in_exactly_one_tenant(self):
		ticket = self.make_ticket(customer=self.hd, contact=self.c1)
		self.assertEqual((ticket.ss_tenant_id, ticket.ss_needs_tenant_review), (self.t1, 0))

	def test_contact_in_none_or_both_is_flagged(self):
		for contact in (self.c2, self.c3):
			with self.subTest(contact=contact):
				ticket = self.make_ticket(customer=self.hd, contact=contact)
				self.assertEqual((ticket.ss_tenant_id, ticket.ss_needs_tenant_review), (None, 1))

	def test_contact_change_rederives_and_logs(self):
		ticket = self.make_ticket(customer=self.hd, contact=self.c2)
		doc = frappe.get_doc("HD Ticket", ticket.name)
		doc.contact = self.c1
		doc.save(ignore_permissions=True)
		self.assertEqual(doc.ss_tenant_id, self.t1)
		[event] = frappe.get_all(
			"Ticket Event",
			filters={"ticket": ticket.name, "event_type": "Tenant Changed"},
			fields=["to_value", "reason", "actor_type"],
		)
		self.assertEqual((event.to_value, event.reason, event.actor_type), (self.t1, "Derived from contact", "System"))

	def test_tenant_set_by_hand_is_kept(self):
		ticket = self.make_ticket(customer=self.hd, contact=self.c2)
		set_ticket_tenant(ticket.name, self.t2, "Confirmed by phone")
		doc = frappe.get_doc("HD Ticket", ticket.name)
		doc.contact = self.c1
		doc.save(ignore_permissions=True)
		self.assertEqual(frappe.db.get_value("HD Ticket", ticket.name, "ss_tenant_id"), self.t2)


class TestProjectDefault(MappingTestCase):
	def setUp(self):
		super().setUp()
		self.customer, self.hd = self.make_customer("PD")

	def test_single_active_project(self):
		project = self.make_project(self.customer, "one")
		self.assertEqual(self.make_ticket(customer=self.hd).ss_project, project)

	def test_two_active_projects_left_empty(self):
		self.make_project(self.customer, "one")
		self.make_project(self.customer, "two")
		self.assertFalse(self.make_ticket(customer=self.hd).ss_project)

	def test_completed_projects_do_not_count(self):
		project = self.make_project(self.customer, "done")
		frappe.db.set_value("Project", project, "status", "Completed")
		self.assertFalse(self.make_ticket(customer=self.hd).ss_project)

	def test_tenant_default_wins(self):
		self.make_project(self.customer, "one")
		tenant_project = self.make_project(self.customer, "tenant")
		self.make_tenant(self.hd, "p", default_project=tenant_project)
		self.assertEqual(self.make_ticket(customer=self.hd).ss_project, tenant_project)


class TestContactSync(MappingTestCase):
	def test_contact_linked_later_becomes_member_once(self):
		customer, hd = self.make_customer("CS")
		contact = self.contact("later")
		doc = frappe.get_doc("Contact", contact)
		doc.append("links", {"link_doctype": "Customer", "link_name": customer})
		doc.save(ignore_permissions=True)
		doc.save(ignore_permissions=True)
		rows = frappe.get_all("HD Customer Member", filters={"parent": hd, "contact_name": contact}, pluck="is_manager")
		self.assertEqual(rows, [0])

		doc.links = []
		doc.save(ignore_permissions=True)  # removing the link keeps the membership
		self.assertTrue(frappe.db.exists("HD Customer Member", {"parent": hd, "contact_name": contact}))


class TestKeptRules(MappingTestCase):
	def test_client_cannot_set_tenant(self):
		_, hd = self.make_customer("R7")
		tenant = self.make_tenant(hd, "r7")
		ticket = self.make_ticket(customer=hd)
		frappe.db.set_value("HD Ticket", ticket.name, "ss_tenant_id", None)
		with self.assertRaises(frappe.PermissionError):
			frappe.client.set_value("HD Ticket", ticket.name, "ss_tenant_id", tenant)
