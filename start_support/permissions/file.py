"""Internal comment files never reach a customer-visible record (Spec 1.2 §9.3, gap G4).

Helpdesk's agent reply attaches files by name (`reply_via_agent` ->
`attach_file_with_doc`), so an agent could attach a file that belongs to an internal
comment to the reply and the ticket, where the customer can download it. A new File
row that points an HD Ticket or Communication at a URL already attached to a Comment
is refused.

Only agent sessions are checked. Customer uploads and incoming email (run as
Administrator) are left alone: Frappe de-duplicates uploads by content, so a row there
can share a comment file's URL when someone sends the same bytes again, which leaks
nothing they did not already have.
"""

import frappe
from frappe import _

from helpdesk.utils import is_agent

CUSTOMER_VISIBLE = ("HD Ticket", "Communication")


def before_insert(doc, method=None):
	if doc.attached_to_doctype not in CUSTOMER_VISIBLE or not doc.file_url:
		return
	user = frappe.session.user
	if user == "Administrator" or not is_agent(user):
		return
	if frappe.db.exists("File", {"file_url": doc.file_url, "attached_to_doctype": "Comment"}):
		frappe.throw(
			_("This file belongs to an internal comment and cannot be attached to a customer-visible record."),
			frappe.PermissionError,
			title=_("Internal file"),
		)
