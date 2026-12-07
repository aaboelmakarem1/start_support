"""Agent workspace setup (Spec 1.5, approved 2026-12-08), run after every migrate.

Every step only fills what is missing and never overwrites an admin's later choice:
- HD Settings brand: name "Start Support" with the StartERP mark (decision U1, internal
  use; final lockup approval is still open before client use).
- English Translation "Replied" -> "Pending Customer" (decision U3). The stored status
  stays "Replied".
- HD Form Script "Start Support - Project by customer" on the new-ticket page (§7, U5).
- Status colours (1.5 acceptance fix 1, 2026-12-08): red/orange/amber stay reserved for
  SLA meaning. Set on every migrate (the decided scheme), through the document so
  Helpdesk's own status rules apply. helpdesk-theme.css maps each option to a token.
"""

import frappe

BRAND_NAME = "Start Support"
BRAND_MARK = "/assets/start_support/brand/starterp-mark.svg"
BRAND_SETTINGS = {"brand_name": BRAND_NAME, "brand_logo": BRAND_MARK, "favicon": BRAND_MARK}

PENDING_CUSTOMER = {"language": "en", "source_text": "Replied", "translated_text": "Pending Customer"}

# Helpdesk colour option per status -> token (helpdesk-theme.css): Black = neutral (--ink-2),
# Yellow = accent (lime), Blue = info, Violet = internal, Green = success, Gray = --ink-3.
STATUS_COLOURS = {
	"Open": "Black",
	"Triaged": "Black",
	"In Progress": "Yellow",
	"Replied": "Blue",
	"Pending Internal": "Violet",
	"Resolved": "Green",
	"Closed": "Gray",
	"Cancelled": "Gray",
}

PROJECT_SCRIPT_NAME = "Start Support - Project by customer"
PROJECT_SCRIPT = """\
// Start Support (Spec 1.5 §7): Project lists only the chosen customer's active projects.
// Without a customer (or with no projects) the field stays disabled.
function setupForm({ doc, call, applyFilters }) {
    async function narrow(customer) {
        let names = [];
        if (customer) {
            try {
                names = await call("start_support.api.customer_projects", { customer });
            } catch (e) {
                names = [];
            }
        }
        applyFilters("ss_project", names && names.length ? names : null);
    }
    narrow(doc.customer);
    return { onChange: { customer: (value) => narrow(value) } };
}
"""


def ensure_workspace():
	ensure_brand()
	ensure_pending_customer_label()
	ensure_project_script()
	ensure_status_colours()


def ensure_status_colours():
	changed = []
	for status, colour in STATUS_COLOURS.items():
		if not frappe.db.exists("HD Ticket Status", status):
			continue
		doc = frappe.get_doc("HD Ticket Status", status)
		if doc.color != colour:
			doc.color = colour
			doc.save(ignore_permissions=True)
			changed.append(status)
	return changed


def ensure_brand():
	"""Fill empty HD Settings brand fields only."""
	current = frappe.db.get_value("HD Settings", "HD Settings", list(BRAND_SETTINGS), as_dict=True) or {}
	missing = {field: value for field, value in BRAND_SETTINGS.items() if not current.get(field)}
	if missing:
		frappe.db.set_single_value("HD Settings", dict(missing))  # it adds modified keys to the dict
		frappe.clear_cache(doctype="HD Settings")
	return missing


def ensure_pending_customer_label():
	"""One English Translation of "Replied"; an existing one (any text) is left alone."""
	filters = {"language": PENDING_CUSTOMER["language"], "source_text": PENDING_CUSTOMER["source_text"]}
	if frappe.db.exists("Translation", filters):
		return False
	frappe.get_doc({"doctype": "Translation", **PENDING_CUSTOMER}).insert(ignore_permissions=True)
	return True


def ensure_project_script():
	"""Create the form script once; a later edit or disable by an admin is kept."""
	if frappe.db.exists("HD Form Script", PROJECT_SCRIPT_NAME):
		return False
	doc = frappe.get_doc(
		{
			"doctype": "HD Form Script",
			"dt": "HD Ticket",
			"apply_to": "Form",
			"enabled": 1,
			"apply_on_new_page": 1,
			"apply_to_customer_portal": 0,
			"apply_to_knowledge_base": 0,
			"is_standard": 0,
			"script": PROJECT_SCRIPT,
		}
	)
	doc.insert(ignore_permissions=True, set_name=PROJECT_SCRIPT_NAME)
	return True
