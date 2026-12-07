# Copyright (c) 2026, Start Dynamics and contributors
# For license information, please see license.txt

"""Support Category: functional area of a request, a tree of at most two levels (Spec 1.1 §4.4, S3).

Level 1 (category) has no parent; level 2 (subcategory) has a level-1 parent. Several
level-1 categories may exist side by side: there is no artificial root.
"""

import frappe
from frappe import _
from frappe.utils.nestedset import NestedSet

MAX_DEPTH = 2


class SupportCategory(NestedSet):
	def validate(self):
		parent = self.parent_support_category
		if parent:
			if parent == self.name:
				frappe.throw(_("A category cannot be its own parent."))
			if frappe.db.get_value("Support Category", parent, "parent_support_category"):
				frappe.throw(
					_("{0} is already a subcategory. Categories can be at most {1} levels deep.").format(
						frappe.bold(parent), MAX_DEPTH
					),
					title=_("Too many levels"),
				)
			if not self.is_new() and self.has_children():
				frappe.throw(
					_("{0} has subcategories, so it cannot become a subcategory itself.").format(
						frappe.bold(self.name)
					),
					title=_("Too many levels"),
				)
		self.is_group = 0 if parent else 1

	def has_children(self) -> bool:
		return bool(frappe.db.exists("Support Category", {"parent_support_category": self.name}))


def get_level(category: str) -> int | None:
	"""1 for a category, 2 for a subcategory, None if it doesn't exist."""
	row = frappe.db.get_value("Support Category", category, ["name", "parent_support_category"], as_dict=True)
	if not row:
		return None
	return 2 if row.parent_support_category else 1
