"""Parse the current layout schema."""


def parse_current(document):
    version = document.get("version")
    if type(version) is not int or version != 2:
        raise ValueError("Unsupported layout version")
    columns = document.get("columns")
    if not isinstance(columns, list) or not all(isinstance(item, str) for item in columns):
        raise ValueError("Expected a list of column names")
    return {"version": 2, "columns": list(columns)}
