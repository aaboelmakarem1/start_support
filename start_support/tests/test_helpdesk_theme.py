"""The /helpdesk agent UI is served with the Start Support brand stylesheets.

Guards Phase 0 risk R4: the www/helpdesk override depends on Helpdesk's
get_context and template path. Run after every helpdesk or frappe update.
"""

import os

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import set_request
from frappe.website.serve import get_response

BRAND_STYLESHEETS = (
	"/assets/start_support/css/tokens.css",
	"/assets/start_support/css/helpdesk-theme.css",
)


class TestHelpdeskTheme(IntegrationTestCase):
	def render_helpdesk(self):
		frappe.set_user("Administrator")
		set_request(method="GET", path="/helpdesk")
		response = get_response()
		return response.status_code, frappe.safe_decode(response.get_data())

	def test_helpdesk_renders(self):
		status, html = self.render_helpdesk()
		self.assertEqual(status, 200)
		self.assertIn("</head>", html)

	def test_brand_stylesheets_linked(self):
		_, html = self.render_helpdesk()
		head = html.split("</head>", 1)[0]
		for href in BRAND_STYLESHEETS:
			self.assertIn(f'<link rel="stylesheet" href="{href}?v=', head, f"{href} is not linked")

	def test_dark_default_script_present(self):
		_, html = self.render_helpdesk()
		self.assertIn("<script data-start-support-theme>", html.split("</head>", 1)[0])

	def test_stylesheet_files_exist(self):
		for href in BRAND_STYLESHEETS:
			relative = href.removeprefix("/assets/start_support/")
			path = frappe.get_app_path("start_support", "public", *relative.split("/"))
			self.assertTrue(os.path.isfile(path), f"{path} is missing")
