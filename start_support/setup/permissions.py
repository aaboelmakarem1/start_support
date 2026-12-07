"""Roles and HD Ticket permission rows, set up after every migrate (Spec 1.2 §5, §12).

HD Ticket's permissions on a Helpdesk site are already held as Custom DocPerm rows, so
Frappe ignores the DocPerm rows in Helpdesk's JSON (frappe/permissions.py). This step
only ADDS or aligns Start Support's own rows; it never touches Helpdesk's. When a site
has no Custom DocPerm for HD Ticket yet, Frappe's setup_custom_perms first copies the
standard rows, so adding ours can never hide Helpdesk's.

Rows are written in code rather than shipped as a Custom DocPerm fixture for that
reason: a fixture import on a site without custom rows would silently drop all of
Helpdesk's standard ticket permissions.
"""

import hashlib
import json

import frappe
from frappe.permissions import setup_custom_perms

from start_support.permissions.roles import NEW_ROLES, PERMLEVEL_1_READ_ONLY, PERMLEVEL_1_READ_WRITE

TICKET = "HD Ticket"

# Level 0 for the new roles: read only. Every internal user also holds Helpdesk's
# "Agent" role, which gives write; Sales and Management are kept read-only by the
# has_permission hook. Frappe requires a level-0 row before a level-1 row.
LEVEL_0 = {"read": 1, "report": 1, "print": 1, "export": 1}

# Fingerprint of Helpdesk 16.3.0's DocPerm rows for HD Ticket (the rows Frappe now
# ignores in favour of the Custom DocPerm set). A Helpdesk update that changes them is
# reported, so it can be reviewed and carried into the custom set by hand (risk R2).
EXPECTED_HELPDESK_PERMS = "bea4811dbcfb211a"
PERM_COLUMNS = (
	"role", "permlevel", "if_owner", "read", "write", "create", "delete", "submit", "cancel",
	"amend", "report", "export", "import", "share", "print", "email", "select",
)  # fmt: skip


def ensure_roles():
	for role in NEW_ROLES:
		if not frappe.db.exists("Role", role):
			frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
				ignore_permissions=True
			)


def desired_ticket_rows() -> list[dict]:
	rows = [{"role": role, "permlevel": 0, **LEVEL_0} for role in NEW_ROLES]
	rows += [{"role": role, "permlevel": 1, "read": 1, "write": 1} for role in PERMLEVEL_1_READ_WRITE]
	rows += [{"role": role, "permlevel": 1, "read": 1, "write": 0} for role in PERMLEVEL_1_READ_ONLY]
	return rows


def ensure_ticket_permissions():
	setup_custom_perms(TICKET)
	changed = False
	for row in desired_ticket_rows():
		key = {"parent": TICKET, "role": row["role"], "permlevel": row["permlevel"], "if_owner": 0}
		values = {k: v for k, v in row.items() if k not in ("role", "permlevel")}
		name = frappe.db.get_value("Custom DocPerm", key)
		if not name:
			frappe.get_doc({"doctype": "Custom DocPerm", "parenttype": "DocType", "parentfield": "permissions", **key, **values}).insert(
				ignore_permissions=True
			)
			changed = True
			continue
		current = frappe.db.get_value("Custom DocPerm", name, list(values), as_dict=True)
		if any(int(current[k] or 0) != v for k, v in values.items()):
			frappe.db.set_value("Custom DocPerm", name, values)
			changed = True
	if changed:
		from frappe.core.doctype.doctype.doctype import validate_permissions_for_doctype

		validate_permissions_for_doctype(TICKET)
		frappe.clear_cache(doctype=TICKET)


def helpdesk_perm_fingerprint(rows: list[dict] | None = None) -> str:
	if rows is None:
		rows = frappe.get_all("DocPerm", filters={"parent": TICKET}, fields=list(PERM_COLUMNS))
	normalised = sorted(json.dumps([str(r.get(c) or 0) for c in PERM_COLUMNS]) for r in rows)
	return hashlib.sha256("\n".join(normalised).encode()).hexdigest()[:16]


def check_helpdesk_perm_drift() -> bool:
	"""True when Helpdesk's own HD Ticket permissions still match the reviewed set."""
	current = helpdesk_perm_fingerprint()
	if current == EXPECTED_HELPDESK_PERMS:
		return True
	frappe.log_error(
		title="Start Support: Helpdesk changed HD Ticket permissions",
		message=(
			f"Helpdesk's DocPerm rows for HD Ticket changed (fingerprint {current}, reviewed "
			f"{EXPECTED_HELPDESK_PERMS}). Frappe ignores them because HD Ticket uses Custom "
			"DocPerm rows. Review the change, carry it into the custom set if needed, then "
			"update EXPECTED_HELPDESK_PERMS in start_support/setup/permissions.py (Spec 1.2 R2)."
		),
	)
	print(f"WARNING: Helpdesk HD Ticket permissions changed (fingerprint {current}); see Error Log")
	return False
