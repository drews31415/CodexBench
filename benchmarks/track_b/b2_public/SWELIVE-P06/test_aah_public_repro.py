"""Public reproduction check for reata/sqllineage issue
"set target table column name from MetaDataProvider".

Every assertion below is grounded in the issue text quoted in the comments.
(Tables are schema-qualified because DummyMetaDataProvider documents its keys as
"schema.table"; the SQL is otherwise the issue's SQL.)
"""
from sqllineage.core.metadata.dummy import DummyMetaDataProvider
from sqllineage.runner import LineageRunner

# Issue: "target's column is id, name"
METADATA = {
    "db.target": ["id", "name"],
    "db.source": ["user_id", "user_name"],
}


def _column_lineage(sql):
    lr = LineageRunner(sql, metadata_provider=DummyMetaDataProvider(METADATA))
    return sorted(tuple(str(col) for col in path) for path in lr.get_column_lineage())


def test_insert_without_column_list_uses_metadata_target_columns():
    # Issue: 'sql: "insert into target select user_id, user_name from source"'
    implicit = _column_lineage("insert into db.target select user_id, user_name from db.source")
    # Issue: 'equal "insert into target(id, name) select user_id, user_name from source"'
    explicit = _column_lineage(
        "insert into db.target(id, name) select user_id, user_name from db.source"
    )
    # Sanity: the explicit form maps user_id -> id and user_name -> name.
    assert explicit == [
        ("db.source.user_id", "db.target.id"),
        ("db.source.user_name", "db.target.name"),
    ]
    # Issue: "use MetaDataProvider, search target table's column" -- the
    # column lineage of the implicit form must equal the explicit form, instead of
    # "column lineage 's target column is user_id, user_name from sql parse".
    assert implicit == explicit
