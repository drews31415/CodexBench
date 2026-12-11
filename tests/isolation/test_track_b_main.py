"""DL-045: the track B Main schedule and slot rules (no Docker, no model)."""

from collections import Counter

from benchmarks.track_b import main


def test_schedule_is_balanced_and_repetition_major():
    slots = main.schedule()
    assert len(slots) == 8 * 5 * 3 == len({s["slot_id"] for s in slots})
    assert set(Counter((s["task_id"], s["condition"]) for s in slots).values()) == {3}
    assert [s["repetition"] for s in slots] == sorted(s["repetition"] for s in slots)
    for start in range(0, len(slots), 5):  # every block is one task with all five conditions
        block = slots[start:start + 5]
        assert len({s["task_id"] for s in block}) == 1 and {s["condition"] for s in block} == set("ABCDE")
    assert main.schedule() == slots


def test_slot_rules():
    def entry(slot, status, launches):
        return {"slot_id": slot, "status": status, "launch_attempts": launches}
    state = main.slot_state([
        entry("s1", "LIVE_RUN_RECORDED", 1),
        entry("s2", "BLOCKED", 0),  # no model call: stays pending
        entry("s3", "BLOCKED", 1),  # model call: one replacement allowed
        entry("s4", "BLOCKED", 1), entry("s4", "BLOCKED", 1),  # second failure closes it as missing
        entry("s5", "REVIEW_REQUIRED", 1),
        entry("s6", "BLOCKED", 1), entry("s6", "LIVE_RUN_RECORDED", 1),
    ])
    assert {k: v[0] for k, v in state.items()} == {"s1": True, "s2": False, "s3": False, "s4": True, "s5": True,
                                                    "s6": True}


def test_limits_are_equal_across_conditions():
    conditions = main.dev_live.EXPERIMENTS["main"][2]
    assert {limits.wall_ms for limits, _ in conditions.values()} == {1_800_000}
    assert conditions["A"][0].max_turns == 1 and conditions["A"][1] == 0
    assert all(conditions[c][0].max_turns == 3 and conditions[c][1] == 2 for c in "BCDE")


def test_remove_tree_deletes_read_only_files(tmp_path):
    import os
    import stat
    work = tmp_path / "work"
    objects = work / "source" / ".git" / "objects" / "ab"
    objects.mkdir(parents=True)
    blob = objects / "cdef"
    blob.write_bytes(b"x")
    os.chmod(blob, stat.S_IREAD)
    assert main.dev_live.remove_tree(work) is True and not work.exists()


def test_public_export_holds_only_slot_fields():
    """The public table carries outcomes and costs, never test names or curator material."""
    from analysis import track_b_public_export as export
    assert not any(word in field for field in export.FIELDS for word in ("test", "gold", "calibration", "f2p"))
    assert export.OUT.relative_to(main.ROOT).as_posix() == "docs/submission/data/track_b"
