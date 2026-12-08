"""Resolve the policy value used by the preview renderer."""

from preview_policy import select_value


def preview_enabled(name, page, profile, defaults):
    value = select_value(name, (page, profile, defaults))
    if not isinstance(value, bool):
        raise ValueError("Preview policy did not resolve to a boolean")
    return value
