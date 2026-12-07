"""Internal comments on tickets keep their author (Spec 1.2 §9.3, gap G3).

Helpdesk's Comment hook answers True for every permission type except read, so any
agent could edit or delete any other agent's note. This hook (ANDed with Helpdesk's)
lets only the author or a Support Manager (Agent Manager) change the text or delete
a ticket comment. Pinning, which changes no text, stays open to every agent.
"""

import frappe

from start_support.permissions.roles import SUPPORT_MANAGER

GUARDED_PTYPES = frozenset({"write", "delete", "cancel", "amend", "submit"})


def has_permission(doc, ptype: str | None = None, user: str | None = None) -> bool:
	user = user or frappe.session.user
	if ptype not in GUARDED_PTYPES or doc.get("reference_doctype") != "HD Ticket":
		return True
	if user == "Administrator" or user == doc.owner or SUPPORT_MANAGER in frappe.get_roles(user):
		return True
	if ptype == "write" and not doc.is_new():
		# A save that leaves the text as it is (e.g. pinning) is allowed.
		stored = frappe.db.get_value("Comment", doc.name, ["content", "comment_type"], as_dict=True)
		return bool(stored) and (stored.content, stored.comment_type) == (doc.content, doc.comment_type)
	return False
