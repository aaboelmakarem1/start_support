"""Serve Helpdesk's agent UI with the Start Support brand stylesheets.

Frappe resolves www pages and Jinja templates in reverse install order, so this page
takes precedence over helpdesk/www/helpdesk/index.{py,html}. It does not copy Helpdesk's
markup: it calls Helpdesk's own get_context, renders Helpdesk's current built template
(whose hashed asset names change with every helpdesk build), and only inserts our
<head> additions before </head>. If the marker is missing, the page is served unchanged.
"""

import frappe
from frappe.utils import get_build_version
from helpdesk.www.helpdesk import index as helpdesk_index

no_cache = 1

HELPDESK_TEMPLATE = "helpdesk/www/helpdesk/index.html"
BRAND_STYLESHEETS = (
	"/assets/start_support/css/fonts.css",  # Spec 1.5 §4
	"/assets/start_support/css/tokens.css",
	"/assets/start_support/css/helpdesk-theme.css",
)
# Spec 1.5 §5/§6 (decision U4): read-only ticket stepper and the list's "Pending Customer"
# label. Deferred; it does nothing when its anchor is missing.
AGENT_SCRIPTS = ("/assets/start_support/js/ticket-stepper.js",)

# Dark is the default for the agent UI (design rules: dark first). frappe-ui keeps the
# user's choice in localStorage["theme"] ("light" | "dark" | "system"); Helpdesk writes
# "light" only when the key is empty. This runs first (classic inline script, before the
# deferred module bundle), so it only fills an empty key and never overrides a choice.
DEFAULT_THEME_SCRIPT = (
	"<script data-start-support-theme>"
	"(function(){try{var t=localStorage.getItem('theme');"
	"if(!t){t='dark';localStorage.setItem('theme',t);}"
	"if(t==='dark'||t==='light'){document.documentElement.setAttribute('data-theme',t);}"
	"}catch(e){}})();"
	"</script>"
)


def get_context(context):
	helpdesk_index.get_context(context)

	html = frappe.render_template(HELPDESK_TEMPLATE, context)
	version = get_build_version()
	links = "".join(
		f'<link rel="stylesheet" href="{href}?v={version}" data-start-support-theme>'
		for href in BRAND_STYLESHEETS
	)
	scripts = "".join(
		f'<script defer src="{src}?v={version}" data-start-support-theme></script>' for src in AGENT_SCRIPTS
	)
	if "</head>" in html:
		html = html.replace("</head>", f"{DEFAULT_THEME_SCRIPT}{links}{scripts}</head>", 1)

	context.start_support_html = html
	return context
