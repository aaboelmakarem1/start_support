"""Start Support roles and who gets what (Spec 1.2 §3 and §5, approved 2026-12-07).

Every internal user is an active HD Agent, which also gives them Helpdesk's "Agent"
role. The roles below only add a scope or a field level on top of that.
"""

import frappe

from helpdesk.utils import is_agent

# Helpdesk roles, reused.
AGENT = "Agent"  # Customer Service Agent (PRD §3.1)
SUPPORT_MANAGER = "Agent Manager"  # "Support Manager", decision P1
HD_CUSTOMER = "HD Customer"
HD_CUSTOMER_MANAGER = "HD Customer Manager"
CUSTOMER_ROLES = (HD_CUSTOMER, HD_CUSTOMER_MANAGER)

# New roles (desk access; created by setup/permissions.py).
TEAM_LEADER = "Support Team Leader"
TECHNICAL = "Support Technical"
CONSULTANT = "Support Consultant"
PROJECT_MANAGER = "Support Project Manager"
SALES = "Support Sales"
MANAGEMENT = "Support Management"
NEW_ROLES = (TEAM_LEADER, TECHNICAL, CONSULTANT, PROJECT_MANAGER, SALES, MANAGEMENT)

# §3.1 scope rule: these see every ticket Helpdesk lets them see.
UNRESTRICTED_ROLES = ("System Manager", SUPPORT_MANAGER, MANAGEMENT)
# A user holding any of these (and no unrestricted role) sees only the union of
# their scopes (§4).
SCOPED_ROLES = (TEAM_LEADER, TECHNICAL, CONSULTANT, PROJECT_MANAGER, SALES)
# Read-only unless the user also holds one of WRITE_ROLES (§3.1).
READ_ONLY_ROLES = (SALES, MANAGEMENT)
WRITE_ROLES = ("System Manager", SUPPORT_MANAGER, TEAM_LEADER, TECHNICAL, CONSULTANT, PROJECT_MANAGER)

# §5, decision P5 (aligned): permlevel 1 on HD Ticket and Ticket Event.
PERMLEVEL_1_READ_WRITE = (TEAM_LEADER, TECHNICAL, SUPPORT_MANAGER)
PERMLEVEL_1_READ_ONLY = (MANAGEMENT,)


def _roles(user: str) -> set[str]:
	# frappe.get_roles is already cached per user and cleared when the user changes.
	return set(frappe.get_roles(user))


def is_internal(user: str) -> bool:
	"""An internal user, as Helpdesk decides it: an active HD Agent (or Administrator)."""
	return is_agent(user)


def scoped_roles(user: str) -> set[str]:
	"""The scoped roles that limit this agent, or an empty set when they see everything."""
	roles = _roles(user)
	if roles & set(UNRESTRICTED_ROLES):
		return set()
	return roles & set(SCOPED_ROLES)


def is_read_only(user: str) -> bool:
	roles = _roles(user)
	return bool(roles & set(READ_ONLY_ROLES)) and not roles & set(WRITE_ROLES)
