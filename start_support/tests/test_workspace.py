"""Spec 1.5 agent workspace tests (approved 2026-12-08).

Covers: the /helpdesk page assets (fonts, stepper script) and their absence on the
portal; the after_migrate setup (brand U1, "Pending Customer" U3, project form script
§7, customer template row); `ticket_progress` (§6, U4); the new-ticket project picker
with its scope rule (§7, U5). Rolled back per class (1.1 guard: COMMIT fails).
"""

import re
from pathlib import Path
from unittest.mock import patch

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request
from frappe.website.serve import get_response

from start_support import api, lifecycle
from start_support.lifecycle import CANCELLED, IN_PROGRESS, REPLIED, RESOLVED, TRIAGED
from start_support.setup import workspace
from start_support.tests.test_lifecycle import RESOLUTION, LifecycleTestCase

APP = Path(frappe.get_app_path("start_support"))
AGENT_ASSETS = (
	"/assets/start_support/css/fonts.css",
	"/assets/start_support/css/tokens.css",
	"/assets/start_support/css/helpdesk-theme.css",
	"/assets/start_support/js/ticket-stepper.js",
)


def render(path):
	frappe.set_user("Administrator")
	set_request(method="GET", path=path)
	response = get_response()
	return response.status_code, frappe.safe_decode(response.get_data())


class TestWorkspacePage(IntegrationTestCase):
	"""No data: Helpdesk's page commits, so this is not a rolled-back data-model test."""

	def test_agent_page_links_fonts_theme_and_stepper(self):
		status, html = render("/helpdesk")
		self.assertEqual(status, 200)
		head = html.split("</head>", 1)[0]
		for href in AGENT_ASSETS:
			self.assertIn(f"{href}?v=", head, href)
		self.assertRegex(head, r'<script defer src="/assets/start_support/js/ticket-stepper\.js\?v=')

	def test_portal_gets_no_agent_assets(self):
		_, html = render("/help")
		self.assertNotRegex(html, r"/assets/start_support/(css|js)/")
		# Helpdesk shares brand name and favicon with the portal (U1 condition: final
		# lockup approval is needed before client use; recorded in the build record).
		self.assertIn("/assets/start_support/brand/starterp-mark.svg", html)

	def test_bundled_files_exist_with_licences(self):
		public = APP / "public"
		for href in AGENT_ASSETS:
			self.assertTrue((public / href.removeprefix("/assets/start_support/")).is_file(), href)
		css = (public / "css" / "fonts.css").read_text()
		for url in re.findall(r'url\("\.\./fonts/([^"]+)"\)', css):
			self.assertTrue((public / "fonts" / url).is_file(), url)
		for font in ("space-grotesk", "jetbrains-mono"):
			licence = (public / "fonts" / font / "OFL.txt").read_text()
			self.assertIn("SIL Open Font License, Version 1.1", licence)
		self.assertNotIn("fonts.googleapis.com", css + (public / "css" / "helpdesk-theme.css").read_text())

	def test_stepper_script_is_guarded(self):
		"""U4: no anchor -> nothing drawn; every entry point wrapped."""
		js = (APP / "public" / "js" / "ticket-stepper.js").read_text()
		self.assertIn('document.getElementById("app-header")', js)
		self.assertIn("if (!anchor()) return;", js)
		self.assertIn("var sync = safe(function", js)
		self.assertIn("var relabelList = safe(function", js)
		self.assertNotIn("__vue", js)  # no Vue internals


class TestWorkspaceSetup(LifecycleTestCase):
	def tearDown(self):
		frappe.clear_cache(doctype="HD Settings")
		super().tearDown()

	def test_brand_fills_only_empty_values(self):
		frappe.db.set_single_value("HD Settings", {"brand_name": "Own name", "brand_logo": None, "favicon": None})
		filled = workspace.ensure_brand()
		self.assertEqual(set(filled), {"brand_logo", "favicon"})
		values = frappe.db.get_value("HD Settings", "HD Settings", ["brand_name", "brand_logo", "favicon"], as_dict=True)
		self.assertEqual(values.brand_name, "Own name")
		self.assertEqual(values.brand_logo, workspace.BRAND_MARK)
		self.assertEqual(workspace.ensure_brand(), {})
		self.assertTrue((APP / "public" / "brand" / "starterp-mark.svg").is_file())

	def test_pending_customer_translation(self):
		workspace.ensure_pending_customer_label()
		workspace.ensure_pending_customer_label()
		rows = frappe.get_all("Translation", filters={"source_text": "Replied", "language": "en"}, fields=["translated_text"])
		self.assertEqual([r.translated_text for r in rows], ["Pending Customer"])
		from helpdesk.api.general import get_translations

		frappe.clear_cache()
		self.assertEqual(self.as_user(self.cs, get_translations).get("Replied"), "Pending Customer")
		# The stored status keeps its name (U3).
		self.assertTrue(frappe.db.exists("HD Ticket Status", REPLIED))

	def test_project_script_record(self):
		workspace.ensure_project_script()
		workspace.ensure_project_script()
		rows = frappe.get_all(
			"HD Form Script",
			filters={"name": workspace.PROJECT_SCRIPT_NAME},
			fields=["dt", "apply_to", "enabled", "apply_on_new_page", "apply_to_customer_portal", "script"],
		)
		self.assertEqual(len(rows), 1)
		row = rows[0]
		self.assertEqual((row.dt, row.apply_to, row.enabled, row.apply_on_new_page, row.apply_to_customer_portal), ("HD Ticket", "Form", 1, 1, 0))
		self.assertIn('applyFilters("ss_project"', row.script)
		self.assertIn("start_support.api.customer_projects", row.script)
		from helpdesk.helpdesk.doctype.hd_form_script.hd_form_script import get_form_script

		self.assertIn(row.script, get_form_script("HD Ticket", apply_on_new_page=True) or [])
		self.assertNotIn(row.script, get_form_script("HD Ticket", apply_on_new_page=True, is_customer_portal=True) or [])

	def test_status_colours(self):
		frappe.db.set_value("HD Ticket Status", "Triaged", "color", "Orange")
		self.assertEqual(workspace.ensure_status_colours(), ["Triaged"])
		self.assertEqual(workspace.ensure_status_colours(), [])
		colours = dict(frappe.get_all("HD Ticket Status", fields=["name", "color"], as_list=True))
		for status, colour in workspace.STATUS_COLOURS.items():
			self.assertEqual(colours.get(status), colour, status)
		# Red, orange and amber stay reserved for SLA meaning.
		self.assertFalse({"Red", "Orange", "Amber"} & set(workspace.STATUS_COLOURS.values()))
		css = (APP / "public" / "css" / "helpdesk-theme.css").read_text()
		for cls in ("ink-gray-9", "gray-500", "yellow-500", "blue-500", "violet-500", "green-500"):
			self.assertIn(f"svg.\\!text-{cls}", css)

	def test_customer_row_before_project_on_new_ticket_form(self):
		from helpdesk.helpdesk.doctype.hd_ticket_template.api import get_one
		from start_support.setup.install import add_default_template_fields

		add_default_template_fields()
		fields = [f.fieldname for f in self.as_user(self.cs, get_one, "Default")["fields"]]
		self.assertIn("customer", fields)
		self.assertEqual(fields.index("customer") + 1, fields.index("ss_project"))
		# The customer portal never gets the agent-only rows.
		portal = [f.fieldname for f in self.as_user(self.cust, get_one, "Default")["fields"]]
		self.assertNotIn("ss_project", portal)


class TestTicketProgress(LifecycleTestCase):
	def progress(self, user, ticket):
		return self.as_user(user, api.ticket_progress, ticket)

	def states(self, data):
		return {s["stage"]: s["state"] for s in data["stages"]}

	def test_new_ticket(self):
		ticket = self.new_ticket(team=False)
		data = self.progress(self.cs, ticket)
		self.assertEqual(data["current"], "Received")
		self.assertEqual(len(data["stages"]), 8)
		self.assertEqual(self.states(data)["Received"], "current")
		self.assertEqual(self.states(data)["Closed"], "upcoming")
		self.assertTrue(data["stages"][0]["reached_at"])
		self.assertEqual(data["reopened_count"], 0)

	def test_in_progress_marks_earlier_stages_done(self):
		ticket = self.new_ticket()
		self.assign(ticket)
		self.set_status(self.cs, ticket, IN_PROGRESS)
		data = self.progress(self.cs, ticket)
		self.assertEqual(data["current"], "In Progress")
		states = self.states(data)
		# The fixture sets the team and status directly (no events): never reached ->
		# skipped (1.5 acceptance, optional fix); Received and Assigned have events.
		self.assertEqual((states["Received"], states["Assigned"]), ("done", "done"))
		self.assertEqual((states["Triaged"], states["Routed"]), ("skipped", "skipped"))
		self.assertEqual(states["Pending / Review"], "upcoming")
		current = next(s for s in data["stages"] if s["state"] == "current")
		self.assertTrue(current["reached_at"])
		self.assertEqual(data["current"], frappe.db.get_value("HD Ticket", ticket, "ss_stepper_stage"))

	def test_triaged_after_routing_is_done_not_skipped(self):
		# UAT 1.6 order: team set and auto-assigned first, status Triaged after; the status
		# event is stored at stage "Assigned", but the ticket was triaged.
		ticket = self.new_ticket()
		self.assign(ticket)
		self.set_status(self.cs, ticket, TRIAGED)
		self.set_status(self.cs, ticket, IN_PROGRESS)
		states = self.states(self.progress(self.cs, ticket))
		self.assertEqual(states["Triaged"], "done")
		self.assertEqual(states["Routed"], "skipped")

	def test_review_label_and_cancelled(self):
		ticket = self.new_ticket()
		self.assign(ticket)
		self.set_status(self.cs, ticket, IN_PROGRESS)
		self.set_status(self.cs, ticket, REPLIED)
		data = self.progress(self.cs, ticket)
		review = next(s for s in data["stages"] if s["stage"] == "Pending / Review")
		self.assertEqual((review["label"], review["state"]), ("Review", "current"))

		other = self.new_ticket()
		self.as_user(self.am, lifecycle.change_status, other, CANCELLED, "Duplicate")
		data = self.progress(self.am, other)
		self.assertEqual(data["current"], "Closed")
		self.assertEqual(data["stages"][-1]["label"], "Cancelled")

	def test_reopen_count(self):
		ticket = self.new_ticket()
		self.assign(ticket)
		frappe.db.set_value("HD Ticket", ticket, "resolution_details", RESOLUTION)
		self.set_status(self.cs, ticket, RESOLVED)
		self.as_user(self.am, lifecycle.reopen_ticket, ticket, "Customer says it is back")
		data = self.progress(self.cs, ticket)
		self.assertEqual(data["reopened_count"], 1)
		self.assertIn(data["current"], ("In Progress", "Assigned"))

	def test_backfilled_history_shows_past_stages_as_done(self):
		ticket = self.new_ticket()
		self.assign(ticket)
		self.set_status(self.cs, ticket, IN_PROGRESS)
		frappe.db.set_value("Ticket Event", {"ticket": ticket, "event_type": "Created"}, "data", '{"backfilled": 1}')
		states = self.states(self.progress(self.cs, ticket))
		self.assertEqual({states[s] for s in ("Received", "Triaged", "Routed", "Assigned")}, {"done"})

	def test_permission_and_no_internal_data(self):
		ticket = self.new_ticket(team=False)
		with self.assertRaises(frappe.PermissionError):
			self.progress(self.tech, ticket)  # out of the technical agent's scope
		with self.assertRaises(frappe.PermissionError):
			self.progress(self.cust_other(), ticket)
		data = self.progress(self.cs, ticket)
		self.assertEqual(set(data), {"ticket", "current", "stages", "reopened_count"})
		for stage in data["stages"]:
			self.assertEqual(set(stage), {"stage", "label", "state", "reached_at"})

	def test_missing_ticket(self):
		with self.assertRaises(frappe.DoesNotExistError):
			self.progress(self.cs, "no-such-ticket")

	def cust_other(self):
		_, hd = self.make_customer("Elsewhere")
		return self.customer_user("elsewhere", hd)


class TestNewTicketProjects(LifecycleTestCase):
	def setUp(self):
		super().setUp()
		self.project = self.make_project(self.customer, "Active")
		self.closed = self.make_project(self.customer, "Done")
		frappe.db.set_value("Project", self.closed, "status", "Completed")
		self.other_customer, self.other_hd = self.make_customer("Other")
		self.foreign = self.make_project(self.other_customer, "Foreign")
		self.new_ticket()  # a ticket of self.hd in the team: the team leader's scope

	def search(self, user, filters, page="/helpdesk/tickets/new", txt=""):
		from start_support.permissions import project_link

		request = frappe._dict(headers={"Referer": f"http://start.erp:8000{page}"})
		with patch.object(frappe.local, "request", request, create=True):
			return self.as_user(user, project_link.search_link, "Project", txt, filters=filters, page_length=10)

	def test_unrestricted_agent_gets_any_customers_active_projects(self):
		self.assertEqual(self.as_user(self.cs, api.customer_projects, self.hd), [self.project])
		self.assertEqual(self.as_user(self.cs, api.customer_projects, self.other_hd), [self.foreign])
		rows = self.search(self.cs, {"name": ["in", [self.project]]})
		self.assertEqual(rows, [{"value": self.project, "description": f"SS Test Active {self.suffix}"}])

	def test_search_drops_inactive_and_accepts_list_filters(self):
		names = [self.project, self.closed]
		self.assertEqual([r["value"] for r in self.search(self.cs, {"name": ["in", names]})], [self.project])
		as_list = [["Project", "name", "in", names]]
		self.assertEqual([r["value"] for r in self.search(self.cs, frappe.as_json(as_list))], [self.project])

	def test_scoped_role_only_customers_in_scope(self):
		self.assertEqual(self.as_user(self.tl, api.customer_projects, self.hd), [self.project])
		self.assertEqual(self.as_user(self.tl, api.customer_projects, self.other_hd), [])
		# A crafted name list does not get round the scope rule.
		rows = self.search(self.tl, {"name": ["in", [self.project, self.foreign]]})
		self.assertEqual([r["value"] for r in rows], [self.project])

	def test_customer_user_and_empty_inputs(self):
		self.assertEqual(self.as_user(self.cust, api.customer_projects, self.hd), [])
		self.assertEqual(self.as_user(self.cs, api.customer_projects, None), [])
		self.assertEqual(self.search(self.cs, None), [])
		self.assertEqual(self.search(self.cs, {"status": "Open"}), [])

	def test_ticket_page_still_uses_the_ticket(self):
		ticket = self.new_ticket()
		rows = self.search(self.cs, {"name": ["in", [self.foreign]]}, page=f"/helpdesk/tickets/{ticket}")
		self.assertEqual([r["value"] for r in rows], [self.project])

	def test_only_name_and_title(self):
		rows = self.search(self.cs, {"name": ["in", [self.project]]})
		self.assertEqual(set(rows[0]), {"value", "description"})
