"""Profiles: choose and order layers by name.

Layer names are dotted: ``base``, ``prod``, ``prod.local``, ``test``. The layers of profile
``prod`` are ``base`` (when present), then every layer whose name is ``prod`` or starts with
``prod.``, shorter names first and then by name. ``local`` layers come last within a
profile so that machine-specific settings win.
"""

from conf_errors import ConfError

BASE = "base"


def profile_of(name: str) -> str:
    return name.split(".", 1)[0]


def _order(name: str) -> tuple:
    parts = name.split(".")
    return (parts[-1] == "local", len(parts), name)


def layers_for(names, profile: str) -> list[str]:
    """The layer names that make up ``profile``, in merge order."""
    if not profile or "." in profile:
        raise ConfError(f"bad profile name: {profile!r}")
    names = list(names)
    chosen = [name for name in names if name != BASE and profile_of(name) == profile]
    if not chosen and profile != BASE:
        raise ConfError(f"no layers for profile {profile}")
    ordered = sorted(chosen, key=_order)
    return ([BASE] if BASE in names else []) + ordered


def profiles(names) -> list[str]:
    """Every profile name found in ``names`` (``base`` excluded), sorted."""
    return sorted({profile_of(name) for name in names if name != BASE})


def select(sources: dict, profile: str) -> list[tuple[str, object]]:
    """``(name, source)`` pairs of ``sources`` for ``profile``, ready for ``Config.load``."""
    return [(name, sources[name]) for name in layers_for(sources, profile)]
