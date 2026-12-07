"""Spec 1.3 decision T6b: one Created event for every ticket created before 1.3."""

from start_support.lifecycle import backfill_created_events


def execute():
	result = backfill_created_events()
	print(f"Start Support 1.3: backfilled Created events for {result['backfilled']} tickets")
