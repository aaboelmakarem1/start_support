"""What customer callers may receive through generic and Helpdesk APIs (Spec 1.2 §9.3).

Decision P7 (Ahmed, 2026-12-07): strip BCC, and every address that belongs to an
internal user, from what customers receive, using override_whitelisted_methods and
no Helpdesk edits. CC addresses of customers stay (pre-launch risk R7).

Each wrapper below is registered in hooks.py `override_whitelisted_methods`. For an
agent (or Administrator) it only calls the method it replaces. For anyone else:
- HD Ticket results lose `_assign`, `_seen` and `_liked_by` (internal-user emails);
- Communication results lose `bcc` and `timeline_links`, and internal-user
  addresses are removed from `recipients`, `cc` and `sender`;
- in both, any other field holding an internal user's address (owner, modified_by,
  raised_by, user, ...) is blanked;
- filters, sorting or grouping on those columns are refused, so they can't be probed;
- the columns can't be written either (set_value / insert).

Gap G1: assign_to.add / add_multiple on HD Ticket are refused for non-agents.

Frappe applies these overrides to HTTP calls only (frappe/handler.py:70,
frappe/api/v2.py:39); document methods such as `get_last_communication` never pass
through them, so start_support.overrides.hd_ticket_class covers those.
"""

import json
import re

import frappe
from frappe import _
from frappe.model.document import Document
from frappe.utils import parse_addr

from helpdesk.utils import is_agent

MODULE = "start_support.permissions.customer_api"

# Paths that are not importable as written in the hook key.
ORIGINALS = {"run_doc_method": "frappe.handler.run_doc_method"}

HIDDEN_COLUMNS = {
	"HD Ticket": ("_assign", "_seen", "_liked_by"),
	"Communication": ("bcc",),
}
ADDRESS_FIELDS = {"Communication": ("recipients", "cc", "sender")}
# Communication Link rows name every contact on the email, internal ones included.
CHILD_TABLES_DROPPED = {"Communication": ("timeline_links",)}


def _pattern(columns) -> re.Pattern:
	return re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(re.escape(c) for c in columns) + r")(?![A-Za-z0-9_])")


PATTERNS = {doctype: _pattern(cols) for doctype, cols in HIDDEN_COLUMNS.items()}


# --- helpers -----------------------------------------------------------------------


def caller_is_customer() -> bool:
	user = frappe.session.user
	return user != "Administrator" and not is_agent(user)


def internal_addresses() -> set[str]:
	"""Email addresses of internal users: System Users (enabled or not) and HD Agents."""
	rows = frappe.get_all("User", filters={"user_type": "System User"}, fields=["name", "email"])
	addresses = {v.lower() for r in rows for v in (r.name, r.email) if v and "@" in v}
	addresses |= {a.lower() for a in frappe.get_all("HD Agent", pluck="name") if a and "@" in a}
	return addresses


def strip_internal(value: str | None, internal: set[str]) -> str | None:
	"""Remove internal addresses from a comma/semicolon separated address list."""
	if not value:
		return value
	kept = []
	for part in re.split(r"[,;\n]", value):
		if not part.strip():
			continue
		_name, email = parse_addr(part.strip())
		if (email or part).strip().lower() not in internal:
			kept.append(part.strip())
	return ", ".join(kept)


def sanitize_row(doctype: str | None, row: dict, internal: set[str] | None = None) -> dict:
	"""Remove hidden columns, clean address lists, and blank any other field whose value
	is an internal user's address (owner, modified_by, raised_by, user, ...)."""
	if doctype not in HIDDEN_COLUMNS:
		return row
	for column in HIDDEN_COLUMNS[doctype]:
		row.pop(column, None)
	for child in CHILD_TABLES_DROPPED.get(doctype, ()):
		row.pop(child, None)
	internal = internal if internal is not None else internal_addresses()
	address_fields = ADDRESS_FIELDS.get(doctype, ())
	for field, value in list(row.items()):
		if field in address_fields:
			row[field] = strip_internal(value, internal)
		elif isinstance(value, str) and value.strip().lower() in internal:
			row[field] = None
	return row


def sanitize_doc(value):
	"""A Document or a document dict, as the caller would have received it."""
	if isinstance(value, Document):
		value = value.as_dict()
	if isinstance(value, dict) and value.get("doctype") in HIDDEN_COLUMNS:
		sanitize_row(value["doctype"], value)
	return value


def _mentions(doctype: str, *values) -> bool:
	pattern = PATTERNS.get(doctype)
	if not pattern:
		return False
	text = json.dumps([v for v in values if v not in (None, "")], default=str)
	return bool(pattern.search(text))


def refuse_if_mentioned(doctype: str, *values):
	if _mentions(doctype, *values):
		frappe.throw(_("Not permitted to query these columns."), frappe.PermissionError)


def _parse_list(value):
	if isinstance(value, str):
		try:
			value = json.loads(value)
		except ValueError:
			value = [v.strip() for v in value.split(",") if v.strip()]
	if isinstance(value, str):
		value = [value]
	return value


def clean_fields(doctype: str, fields):
	"""Drop requested fields that reference a hidden column."""
	if fields in (None, ""):
		return fields
	parsed = _parse_list(fields)
	if not isinstance(parsed, list):
		return fields
	kept = [f for f in parsed if not _mentions(doctype, f)]
	return kept or ["name"]


def _truthy(value) -> bool:
	return value not in (False, 0, "0", "false", "False", "", None)


def _previous(cmd: str, name: str):
	"""The method this wrapper replaces: the override registered before ours, else the original."""
	hooks = frappe.get_hooks("override_whitelisted_methods", {}).get(cmd, [])
	mine = f"{MODULE}.{name}"
	index = hooks.index(mine) if mine in hooks else len(hooks)
	path = hooks[index - 1] if index > 0 else ORIGINALS.get(cmd, cmd)
	return frappe.get_attr(path)


# --- frappe.client -----------------------------------------------------------------


@frappe.whitelist()
def get_list(**kwargs):
	previous = _previous("frappe.client.get_list", "get_list")
	doctype = kwargs.get("doctype")
	if doctype not in HIDDEN_COLUMNS or not caller_is_customer():
		return frappe.call(previous, **kwargs)
	refuse_if_mentioned(
		doctype, kwargs.get("filters"), kwargs.get("or_filters"), kwargs.get("order_by"), kwargs.get("group_by")
	)
	if kwargs.get("fields") is not None:
		kwargs["fields"] = clean_fields(doctype, kwargs["fields"])
	want_dict = _truthy(kwargs.get("as_dict", True))
	kwargs["as_dict"] = True
	internal = internal_addresses()
	rows = [sanitize_row(doctype, dict(r), internal) for r in frappe.call(previous, **kwargs)]
	return rows if want_dict else [list(r.values()) for r in rows]


@frappe.whitelist()
def get_count(**kwargs):
	previous = _previous("frappe.client.get_count", "get_count")
	doctype = kwargs.get("doctype")
	if doctype in HIDDEN_COLUMNS and caller_is_customer():
		refuse_if_mentioned(doctype, kwargs.get("filters"))
	return frappe.call(previous, **kwargs)


@frappe.whitelist()
def get(**kwargs):
	result = frappe.call(_previous("frappe.client.get", "get"), **kwargs)
	return sanitize_doc(result) if caller_is_customer() else result


@frappe.whitelist()
def get_value(**kwargs):
	previous = _previous("frappe.client.get_value", "get_value")
	doctype = kwargs.get("doctype")
	if doctype not in HIDDEN_COLUMNS or not caller_is_customer():
		return frappe.call(previous, **kwargs)
	refuse_if_mentioned(doctype, kwargs.get("filters"))
	fieldname = kwargs.get("fieldname")
	parsed = _parse_list(fieldname)
	if isinstance(parsed, dict):
		refuse_if_mentioned(doctype, parsed)
		cleaned = parsed
	else:
		cleaned = [f for f in parsed if not _mentions(doctype, f)]
		if not cleaned:
			frappe.throw(_("Not permitted to read these columns."), frappe.PermissionError)
	want_dict = _truthy(kwargs.get("as_dict", True))
	kwargs.update(fieldname=cleaned, as_dict=True)
	result = frappe.call(previous, **kwargs)
	if not result:
		return result
	result = sanitize_row(doctype, dict(result))
	if want_dict:
		return result
	values = list(result.values())
	return values[0] if len(values) == 1 else values


@frappe.whitelist(methods=["POST", "PUT"])
def set_value(**kwargs):
	previous = _previous("frappe.client.set_value", "set_value")
	if caller_is_customer():
		doctype = kwargs.get("doctype")
		fieldname = kwargs.get("fieldname")
		names = list(_parse_list(fieldname)) if not isinstance(fieldname, dict) else list(fieldname)
		if doctype in HIDDEN_COLUMNS and _mentions(doctype, names):
			frappe.throw(_("Not permitted to write these columns."), frappe.PermissionError)
		return sanitize_doc(frappe.call(previous, **kwargs))
	return frappe.call(previous, **kwargs)


@frappe.whitelist(methods=["POST", "PUT"])
def insert(**kwargs):
	previous = _previous("frappe.client.insert", "insert")
	if caller_is_customer():
		doc = kwargs.get("doc")
		parsed = frappe.parse_json(doc) if isinstance(doc, str) else doc
		doctype = (parsed or {}).get("doctype")
		if doctype in HIDDEN_COLUMNS and _mentions(doctype, list((parsed or {}).keys())):
			frappe.throw(_("Not permitted to write these columns."), frappe.PermissionError)
		return sanitize_doc(frappe.call(previous, **kwargs))
	return frappe.call(previous, **kwargs)


# --- frappe.desk.reportview ----------------------------------------------------------


def _guard_form_dict(doctype: str, drop_addresses: bool = False):
	form = frappe.local.form_dict
	refuse_if_mentioned(
		doctype, form.get("filters"), form.get("or_filters"), form.get("order_by"), form.get("group_by")
	)
	if form.get("fields") is not None:
		fields = clean_fields(doctype, form.get("fields"))
		if drop_addresses:
			blocked = _pattern(ADDRESS_FIELDS.get(doctype, ()) + HIDDEN_COLUMNS[doctype])
			fields = [f for f in fields if not blocked.search(json.dumps(f, default=str))] or ["name"]
		form["fields"] = json.dumps(fields)


@frappe.whitelist()
def reportview_get(**kwargs):
	previous = _previous("frappe.desk.reportview.get", "reportview_get")
	doctype = frappe.local.form_dict.get("doctype")
	if doctype not in HIDDEN_COLUMNS or not caller_is_customer():
		return previous()
	_guard_form_dict(doctype)
	result = previous()
	if not isinstance(result, dict) or "keys" not in result:
		return result
	keys = list(result["keys"])
	drop = {i for i, k in enumerate(keys) if _mentions(doctype, k)}
	addresses = {
		i for i, k in enumerate(keys) if k.strip("`").split(".")[-1].strip("`") in ADDRESS_FIELDS.get(doctype, ())
	}
	internal = internal_addresses() if addresses else set()
	result["keys"] = [k for i, k in enumerate(keys) if i not in drop]
	result["values"] = [
		[strip_internal(v, internal) if i in addresses else v for i, v in enumerate(row) if i not in drop]
		for row in result.get("values", [])
	]
	return result


@frappe.whitelist()
def export_query(**kwargs):
	previous = _previous("frappe.desk.reportview.export_query", "export_query")
	doctype = frappe.local.form_dict.get("doctype")
	if doctype in HIDDEN_COLUMNS and caller_is_customer():
		# The export writes the file itself, so address columns can't be cleaned row by
		# row: customers get none of them.
		_guard_form_dict(doctype, drop_addresses=True)
	return previous()


# --- document methods and Helpdesk ---------------------------------------------------


@frappe.whitelist()
def run_doc_method(**kwargs):
	result = frappe.call(_previous("run_doc_method", "run_doc_method"), **kwargs)
	if not caller_is_customer():
		return result
	docs = frappe.local.response.get("docs")
	if docs:
		frappe.local.response["docs"] = [sanitize_doc(d) for d in docs]
	return sanitize_doc(result)


@frappe.whitelist()
def get_one(name: str):
	"""Helpdesk's portal ticket page (hd_ticket.api.get_one), without internal addresses."""
	previous = _previous("helpdesk.helpdesk.doctype.hd_ticket.api.get_one", "get_one")
	result = previous(name=name)
	if not caller_is_customer():
		return result
	sanitize_row("HD Ticket", result)
	internal = internal_addresses()
	for communication in result.get("communications") or []:
		sanitize_row("Communication", communication, internal)
		author = communication.get("user")
		if isinstance(author, dict) and (author.get("email") or "").lower() in internal:
			author.pop("email", None)
	return result


# --- assignment (gap G1) -------------------------------------------------------------


def _refuse_ticket_assignment(args):
	parsed = frappe.parse_json(args) if args else frappe.local.form_dict
	if (parsed or {}).get("doctype") == "HD Ticket" and caller_is_customer():
		frappe.throw(_("Only agents can assign tickets."), frappe.PermissionError)


@frappe.whitelist()
def assign_to_add(**kwargs):
	_refuse_ticket_assignment(kwargs.get("args"))
	return frappe.call(_previous("frappe.desk.form.assign_to.add", "assign_to_add"), **kwargs)


@frappe.whitelist()
def assign_to_add_multiple(**kwargs):
	_refuse_ticket_assignment(kwargs.get("args"))
	return frappe.call(_previous("frappe.desk.form.assign_to.add_multiple", "assign_to_add_multiple"), **kwargs)


# --- portal list filters (1.2 follow-up, 2026-12-07) ----------------------------------


@frappe.whitelist()
def getdoctype(**kwargs):
	"""Helpdesk's getdoctype override, then: customers get HD Ticket meta without our
	`ss_` fields as standard filters. The portal ticket list builds its quick filters
	from them, and customers can't search Support Tenant, Project, Support Product or
	Support Category. Agents keep them."""
	result = frappe.call(_previous("frappe.desk.form.load.getdoctype", "getdoctype"), **kwargs)
	if kwargs.get("doctype") != "HD Ticket" or not caller_is_customer():
		return result
	for meta in frappe.local.response.get("docs") or []:
		if isinstance(meta, dict) and meta.get("name") == "HD Ticket":
			for field in meta.get("fields") or []:
				if (field.get("fieldname") or "").startswith("ss_"):
					field["in_standard_filter"] = 0
	return result
