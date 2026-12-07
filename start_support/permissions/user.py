"""Customers stay Website Users (Spec 1.2 §3.2, AC-014).

A user holding a customer role (HD Customer, HD Customer Manager) may not also hold
a role with desk access, or they would become a System User and reach /desk.
"""

import frappe
from frappe import _

from start_support.permissions.roles import CUSTOMER_ROLES

AUTOMATIC_ROLES = frozenset({"Administrator", "Guest", "All", "Desk User"})


def validate(doc, method=None):
	roles = {row.role for row in doc.get("roles") or []}
	if not roles & set(CUSTOMER_ROLES):
		return
	others = roles - set(CUSTOMER_ROLES) - AUTOMATIC_ROLES
	desk_roles = (
		frappe.get_all("Role", filters={"name": ["in", list(others)], "desk_access": 1}, pluck="name")
		if others
		else []
	)
	if desk_roles:
		frappe.throw(
			_("{0} is a customer user and cannot also have desk roles: {1}.").format(
				frappe.bold(doc.name), ", ".join(sorted(desk_roles))
			),
			frappe.PermissionError,
			title=_("Customer users cannot use the desk"),
		)
