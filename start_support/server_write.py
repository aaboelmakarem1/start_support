"""Mark a block of server code as allowed to write server-owned HD Ticket fields.

The marker lives in request-local flags, which a client cannot set, and is restored
when the block ends (Spec 1.1 §3.2: server-owned fields, risk R7).
"""

from contextlib import contextmanager

import frappe

FLAG = "ss_server_write"


@contextmanager
def server_write():
	previous = frappe.local.flags.get(FLAG)
	frappe.local.flags[FLAG] = True
	try:
		yield
	finally:
		frappe.local.flags[FLAG] = previous


def is_server_write() -> bool:
	return bool(frappe.local.flags.get(FLAG))
