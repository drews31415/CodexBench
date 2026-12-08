from layout import load_layout


def test_v1_migrates_empty_missing_and_populated_panels():
    original = {"version": 1, "panels": []}
    assert load_layout(original) == {"version": 2, "columns": []}
    assert original == {"version": 1, "panels": []}
    assert load_layout({"version": 1}) == {"version": 2, "columns": ["overview"]}
    assert load_layout({"version": 1, "panels": ["news", "weather"]}) == {
        "version": 2, "columns": ["news", "weather"]
    }


def test_v2_keeps_columns_and_rejects_invalid_layouts():
    document = {"version": 2, "columns": ["weather", "news"]}
    assert load_layout(document) == document
    for invalid in (
        {"version": 3, "columns": []},
        {"version": True, "panels": []},
        {"version": 2.0, "columns": []},
        {"version": 2, "columns": ["weather", 5]},
        {"version": 1, "panels": "news"},
    ):
        try:
            load_layout(invalid)
        except ValueError:
            continue
        raise AssertionError("An invalid layout must raise ValueError")
