from preview import preview_enabled


def test_none_inherits_and_preserves_precedence():
    page = {"compact": None}
    profile = {"compact": True}
    defaults = {"compact": False}
    assert preview_enabled("compact", page, profile, defaults) is True
    assert preview_enabled("compact", {}, {"compact": None}, {"compact": True}) is True
    assert (page, profile, defaults) == ({"compact": None}, {"compact": True}, {"compact": False})


def test_false_overrides_and_missing_policy_raises():
    assert preview_enabled("compact", {"compact": False}, {}, {}) is False
    assert preview_enabled("compact", {}, {"compact": False}, {"compact": True}) is False
    try:
        preview_enabled("compact", {}, {}, {})
    except ValueError:
        return
    raise AssertionError("A missing policy must raise ValueError")
