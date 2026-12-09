"""Public reproduction check for reata/sqllineage issue #564.

Issue: "Not fully processed top-level subquery in DML".
Every assertion below is grounded in the issue text quoted in the comments.
"""
import pytest

from sqllineage.runner import LineageRunner


# Issue SQL: "INSERT INTO tab1 (col1, col2) ((SELECT * FROM tab2 UNION SELECT * FROM tab3))"
#            "INSERT INTO tab1 (col1, col2) (((SELECT * FROM tab2 UNION SELECT * FROM tab3)))"
@pytest.mark.parametrize(
    "sql",
    [
        "INSERT INTO tab1 (col1, col2) ((SELECT * FROM tab2 UNION SELECT * FROM tab3))",
        "INSERT INTO tab1 (col1, col2) (((SELECT * FROM tab2 UNION SELECT * FROM tab3)))",
    ],
)
def test_parenthesized_top_level_subquery_in_insert(sql):
    # Issue repro: 'lr = LineageRunner(sql, dialect="redshift")'
    lr = LineageRunner(sql, dialect="redshift")
    # Issue "Expected behavior":
    #   Source Tables:
    #       <default>.tab2
    #       <default>.tab3
    assert sorted(str(t) for t in lr.source_tables) == [
        "<default>.tab2",
        "<default>.tab3",
    ]
    # Issue "Expected behavior":
    #   Target Tables:
    #       <default>.tab1
    assert sorted(str(t) for t in lr.target_tables) == ["<default>.tab1"]
