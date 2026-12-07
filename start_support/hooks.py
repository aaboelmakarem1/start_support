app_name = "start_support"
app_title = "Start Support"
app_publisher = "Start Dynamics"
app_description = "Omnichannel customer support built on Frappe Helpdesk"
app_email = "info@startdynamics.co"
app_license = "agpl-3.0"

# Apps
# ------------------

required_apps = ["helpdesk"]

# Each item in the list will be shown as an app in the apps page
# add_to_apps_screen = [
# 	{
# 		"name": "start_support",
# 		"logo": "/assets/start_support/logo.png",
# 		"title": "Start Support",
# 		"route": "/start_support",
# 		"has_permission": "start_support.api.permission.has_app_permission",
# 	}
# ]

# The dock, the rail down the left of the desk, is a document rather than a hook. Author it in
# Manage Dock on a developer-mode site and press Export to App, and it is written to
# `start_support/dock/start_support/start_support.json` for git to carry. An app that ships none has no
# rail: its sidebar gets a switcher in the header instead.
#
# A companion app, one that extends a host app rather than standing on its own, says so with
# `mount_on` on that same record, and its entries are appended to the host's rail. Mounting keeps
# the companion off the apps screen, so it takes precedence over any add_to_apps_screen above.

# Includes in <head>
# ------------------

# include js, css files in header of desk.html
# app_include_css = "/assets/start_support/css/start_support.css"
# app_include_js = "/assets/start_support/js/start_support.js"

# include js, css files in header of web template
# web_include_css = "/assets/start_support/css/start_support.css"
# web_include_js = "/assets/start_support/js/start_support.js"

# include custom scss in every website theme (without file extension ".scss")
# website_theme_scss = "start_support/public/scss/website"

# include js, css files in header of web form
# webform_include_js = {"doctype": "public/js/doctype.js"}
# webform_include_css = {"doctype": "public/css/doctype.css"}

# include js in page
# page_js = {"page" : "public/js/file.js"}

# include js in doctype views
# doctype_js = {"doctype" : "public/js/doctype.js"}
# doctype_list_js = {"doctype" : "public/js/doctype_list.js"}
# doctype_kanban_js = {"doctype" : "public/js/doctype_kanban.js"}
# doctype_tree_js = {"doctype" : "public/js/doctype_tree.js"}
# doctype_calendar_js = {"doctype" : "public/js/doctype_calendar.js"}

# Svg Icons
# ------------------
# include app icons in desk
# app_include_icons = "start_support/public/icons.svg"

# Home Pages
# ----------

# application home page (will override Website Settings)
# home_page = "login"

# website user home page (by Role)
# role_home_page = {
# 	"Role": "home_page"
# }

# Generators
# ----------

# automatically create page for each record of this doctype
# website_generators = ["Web Page"]

# automatically load and sync documents of this doctype from downstream apps
# importable_doctypes = [doctype_1]

# Jinja
# ----------

# add methods and filters to jinja environment
# jinja = {
# 	"methods": "start_support.utils.jinja_methods",
# 	"filters": "start_support.utils.jinja_filters"
# }

# Installation
# ------------

# before_install = "start_support.install.before_install"
# after_install = "start_support.install.after_install"

# Uninstallation
# ------------

# before_uninstall = "start_support.uninstall.before_uninstall"
# after_uninstall = "start_support.uninstall.after_uninstall"

# Integration Setup
# ------------------
# To set up dependencies/integrations with other apps
# Name of the app being installed is passed as an argument

# before_app_install = "start_support.utils.before_app_install"
# after_app_install = "start_support.utils.after_app_install"

# Integration Cleanup
# -------------------
# To clean up dependencies/integrations with other apps
# Name of the app being uninstalled is passed as an argument

# before_app_uninstall = "start_support.utils.before_app_uninstall"
# after_app_uninstall = "start_support.utils.after_app_uninstall"

# Build
# ------------------
# To hook into the build process

# after_build = "start_support.build.after_build"

# To hook into the build process of other apps
# The list of apps being built is passed as an argument

# after_app_build = "start_support.build.after_app_build"

# Desk Notifications
# ------------------
# See frappe.core.notifications.get_notification_config

# notification_config = "start_support.notifications.get_notification_config"

# Awesome Bar
# -----------
# Extra search results: list of dicts with label, description, route, index.
# route: ["List", "ToDo"], "/desk/docs/some/page", or "https://example.com"
# awesomebar_search = ["start_support.search.awesomebar_results"]

# Permissions
# -----------
# Permissions evaluated in scripted ways

# Spec 1.2: these are ANDed with Helpdesk's own hooks, so they only narrow access.
permission_query_conditions = {
	"HD Ticket": "start_support.permissions.hd_ticket.permission_query_conditions",
	"Ticket Event": "start_support.permissions.ticket_event.permission_query_conditions",
}

has_permission = {
	"HD Ticket": "start_support.permissions.hd_ticket.has_permission",
	"Ticket Event": "start_support.permissions.ticket_event.has_permission",
	"Comment": "start_support.permissions.comment.has_permission",
}

# Document Events
# ---------------
# Hook on document methods and events

doc_events = {
	"HD Ticket": {
		"validate": "start_support.overrides.hd_ticket.validate",
		"on_update": "start_support.overrides.hd_ticket.on_update",
	},
	# Spec 1.2 §3.2: customer users never hold a desk role (AC-014).
	"ToDo": {
		"on_update": "start_support.lifecycle.on_todo_change",
		"on_trash": "start_support.lifecycle.on_todo_change",
	},
	"HD Customer": {"validate": "start_support.mapping.validate_hd_customer"},
	"Contact": {"on_update": "start_support.mapping.on_contact_update"},
	"User": {"validate": "start_support.permissions.user.validate"},
	# Spec 1.2 §9.3 G4: internal comment files stay off customer-visible records.
	"File": {"before_insert": "start_support.permissions.file.before_insert"},
}

# Idempotent setup after every migrate (Spec 1.1 §6): adds missing Start Support rows
# to Helpdesk's Default ticket template, never edits or removes existing rows.
after_migrate = ["start_support.setup.install.after_migrate"]

# Fixtures
# --------
# Only records owned by the "Start Support" module are exported, so Helpdesk's own
# customisations are never captured.
fixtures = [
	{"dt": "Custom Field", "filters": [["module", "=", "Start Support"]]},
	{"dt": "Property Setter", "filters": [["module", "=", "Start Support"]]},
]

# Helpdesk agent UI theming
# -------------------------
# start_support/www/helpdesk/ takes precedence over helpdesk's page of the same route
# (Frappe resolves www pages and Jinja templates in reverse install order). It renders
# helpdesk's own built template unchanged and only adds the brand stylesheets.

# Scheduled Tasks
# ---------------

# scheduler_events = {
# 	"all": [
# 		"start_support.tasks.all"
# 	],
# 	"daily": [
# 		"start_support.tasks.daily"
# 	],
# 	"hourly": [
# 		"start_support.tasks.hourly"
# 	],
# 	"weekly": [
# 		"start_support.tasks.weekly"
# 	],
# 	"monthly": [
# 		"start_support.tasks.monthly"
# 	],
# }

# Testing
# -------

# before_tests = "start_support.install.before_tests"

# Extend DocType Class
# ------------------------------
#
# Specify custom mixins to extend the standard doctype controller.
# Spec 1.2 §9.3 G1/G2: guards on two Helpdesk document methods.
extend_doctype_class = {
	"HD Ticket": ["start_support.overrides.hd_ticket_class.HDTicketGuards"],
}

# Overriding Methods
# ------------------------------
#
# Spec 1.2 §9.3, decision P7 (and G1 for assign_to): for customer callers, internal
# addresses are stripped and ticket assignment is refused. Agents pass straight through.
_CUSTOMER_API = "start_support.permissions.customer_api"
override_whitelisted_methods = {
	"frappe.client.get": f"{_CUSTOMER_API}.get",
	"frappe.client.get_list": f"{_CUSTOMER_API}.get_list",
	"frappe.client.get_count": f"{_CUSTOMER_API}.get_count",
	"frappe.client.get_value": f"{_CUSTOMER_API}.get_value",
	"frappe.client.set_value": f"{_CUSTOMER_API}.set_value",
	"frappe.client.insert": f"{_CUSTOMER_API}.insert",
	"frappe.desk.reportview.get": f"{_CUSTOMER_API}.reportview_get",
	"frappe.desk.reportview.export_query": f"{_CUSTOMER_API}.export_query",
	"run_doc_method": f"{_CUSTOMER_API}.run_doc_method",
	"helpdesk.helpdesk.doctype.hd_ticket.api.get_one": f"{_CUSTOMER_API}.get_one",
	"frappe.desk.form.assign_to.add": f"{_CUSTOMER_API}.assign_to_add",
	"frappe.desk.form.assign_to.add_multiple": f"{_CUSTOMER_API}.assign_to_add_multiple",
	# Chained after Helpdesk's own override: hides ss_ quick filters on the portal.
	"frappe.desk.form.load.getdoctype": f"{_CUSTOMER_API}.getdoctype",
	# ss_project picker for agents without Project read (1.3 acceptance, item 8)
	"frappe.desk.search.search_link": "start_support.permissions.project_link.search_link",
}
#
# each overriding function accepts a `data` argument;
# generated from the base implementation of the doctype dashboard,
# along with any modifications made in other Frappe apps
# override_doctype_dashboards = {
# 	"Task": "start_support.task.get_dashboard_data"
# }

# exempt linked doctypes from being automatically cancelled
#
# auto_cancel_exempted_doctypes = ["Auto Repeat"]

# Ignore links to specified DocTypes when deleting documents
# -----------------------------------------------------------

# ignore_links_on_delete = ["Communication", "ToDo"]

# Request Events
# ----------------
# before_request = ["start_support.utils.before_request"]
# after_request = ["start_support.utils.after_request"]

# Job Events
# ----------
# before_job = ["start_support.utils.before_job"]
# after_job = ["start_support.utils.after_job"]

# User Data Protection
# --------------------

# user_data_fields = [
# 	{
# 		"doctype": "{doctype_1}",
# 		"filter_by": "{filter_by}",
# 		"redact_fields": ["{field_1}", "{field_2}"],
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_2}",
# 		"filter_by": "{filter_by}",
# 		"partial": 1,
# 	},
# 	{
# 		"doctype": "{doctype_3}",
# 		"strict": False,
# 	},
# 	{
# 		"doctype": "{doctype_4}"
# 	}
# ]

# Authentication and authorization
# --------------------------------

# auth_hooks = [
# 	"start_support.auth.validate"
# ]

# on_social_login = "start_support.auth.on_social_login"

# Automatically update python controller files with type annotations for this app.
# export_python_type_annotations = True

# default_log_clearing_doctypes = {
# 	"Logging DocType Name": 30  # days to retain logs
# }

# Translation
# ------------
# List of apps whose translatable strings should be excluded from this app's translations.
# ignore_translatable_strings_from = []

