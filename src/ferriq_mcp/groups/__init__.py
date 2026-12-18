"""Tool groups. Each module has a `register(server)` function."""

GROUPS = ("verify", "simulate", "hardware", "tutor", "spec")
DEFAULT_GROUPS = ("verify", "simulate")
RENAMED = {"unit_tests": "spec", "flow": "spec"}
"""Groups that no longer exist, and the group that took their place."""
