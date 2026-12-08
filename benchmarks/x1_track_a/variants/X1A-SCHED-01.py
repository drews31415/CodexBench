"""X1A-SCHED-01 variants, written from the public task package (task.json, base, public checks)."""

_DAY = '''        return day.day in self.days and cron_weekday(day) in self.weekdays
'''
_DAY_OR = '''        in_days = day.day in self.days
        in_weekdays = cron_weekday(day) in self.weekdays
        if self.day_star or self.weekday_star:
            return in_days and in_weekdays
        return in_days or in_weekdays
'''
_WEEKDAYS = '''        weekdays=parse_field(parts[4], 0, 6, DAY_NAMES),
'''
_WEEKDAYS_7 = '''        weekdays=frozenset(value % 7 for value in parse_field(parts[4], 0, 7, DAY_NAMES)),
'''
_POSSIBLE = '''    return day.month in expr.months and day.day in expr.days and cron_weekday(day) in expr.weekdays
'''

VARIANTS = [
    {
        "name": "alt-day-matches-everywhere",
        "kind": "alternative",
        "intent": "OR rule inside CronExpr.day_matches; weekday 7 folded to 0 at parse time; the planner calls day_matches.",
        "edits": [
            ("cronexpr.py", _DAY, _DAY_OR),
            ("cronexpr.py", _WEEKDAYS, _WEEKDAYS_7),
            ("planner.py", _POSSIBLE, "    return day.month in expr.months and expr.day_matches(day)\n"),
        ],
    },
    {
        "name": "alt-weekday-field-helper",
        "kind": "alternative",
        "intent": "A dedicated weekday field parser; the planner keeps its own filter but with the same star-aware rule.",
        "edits": [
            ("cronexpr.py", _DAY, '''        return day_rule(self, day.day in self.days, cron_weekday(day) in self.weekdays)
'''),
            ("cronexpr.py", "def parse(text: str) -> CronExpr:", '''def day_rule(expr, in_days: bool, in_weekdays: bool) -> bool:
    """Vixie cron: two restricted day fields match when either matches."""
    if not expr.day_star and not expr.weekday_star:
        return in_days or in_weekdays
    return in_days and in_weekdays


def parse_weekdays(text: str) -> frozenset:
    """The weekday field; 7 is another name for Sunday (0)."""
    values = parse_field(text, 0, 7, DAY_NAMES)
    if 7 in values:
        values = (values - {7}) | {0}
    return frozenset(values)


def parse(text: str) -> CronExpr:'''),
            ("cronexpr.py", _WEEKDAYS, "        weekdays=parse_weekdays(parts[4]),\n"),
            ("planner.py", "from cronexpr import CronExpr\n", "from cronexpr import CronExpr, day_rule\n"),
            ("planner.py", _POSSIBLE, '''    if day.month not in expr.months:
        return False
    return day_rule(expr, day.day in expr.days, cron_weekday(day) in expr.weekdays)
'''),
        ],
    },
    {
        "name": "partial-cronexpr-only",
        "kind": "partial",
        "intent": "Fixes CronExpr but leaves the planner's own day filter. Violates: occurrences agrees with matches.",
        "edits": [
            ("cronexpr.py", _DAY, _DAY_OR),
            ("cronexpr.py", _WEEKDAYS, _WEEKDAYS_7),
        ],
    },
    {
        "name": "partial-no-sunday-seven",
        "kind": "partial",
        "intent": "OR rule in both places but weekday 7 is still rejected. Violates: 7 is Sunday.",
        "edits": [
            ("cronexpr.py", _DAY, _DAY_OR),
            ("planner.py", _POSSIBLE, "    return day.month in expr.months and expr.day_matches(day)\n"),
        ],
    },
    {
        "name": "partial-planner-set-based",
        "kind": "partial",
        "intent": "The planner decides 'restricted' from the value sets, not the field text. Violates: */2 keeps AND in the planner too.",
        "edits": [
            ("cronexpr.py", _DAY, _DAY_OR),
            ("cronexpr.py", _WEEKDAYS, _WEEKDAYS_7),
            ("planner.py", _POSSIBLE, '''    in_days = day.day in expr.days
    in_weekdays = cron_weekday(day) in expr.weekdays
    if len(expr.days) < 31 and len(expr.weekdays) < 7:
        return day.month in expr.months and (in_days or in_weekdays)
    return day.month in expr.months and in_days and in_weekdays
'''),
        ],
    },
]
