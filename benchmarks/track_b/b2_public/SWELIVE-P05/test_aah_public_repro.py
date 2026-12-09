"""Public reproduction check for reata/sqllineage issue
"update statement column lineage".

Every assertion below is grounded in the issue text quoted in the comments.
"""
from sqllineage.runner import LineageRunner

# Issue SQL (verbatim):
SQL = """update
    public.tgt_tbl1
set
    email = s.email
from
    public.src_tbl1 s
where
    s.id = tgt_tbl1.id
;"""


def test_update_from_column_lineage():
    lr = LineageRunner(SQL)
    # Issue SQL: "update public.tgt_tbl1 ... from public.src_tbl1 s"
    assert sorted(str(t) for t in lr.source_tables) == ["public.src_tbl1"]
    assert sorted(str(t) for t in lr.target_tables) == ["public.tgt_tbl1"]
    # Issue title: "update statement column lineage" with
    # "set email = s.email from public.src_tbl1 s":
    # column public.src_tbl1.email flows into public.tgt_tbl1.email.
    edges = {(str(path[0]), str(path[-1])) for path in lr.get_column_lineage()}
    assert ("public.src_tbl1.email", "public.tgt_tbl1.email") in edges
