"""Run the two DEV-06 modules with only case inputs inside the reviewed Docker worker."""

import ast
import json
from math import isfinite
import sys
from traceback import walk_tb


ENTRIES = {"unit_factors.py": ("scale_and_offset", ("unit",)),
           "temperature.py": ("convert_temperature", ("value", "from_unit", "to_unit"))}
BUILTINS = {value.__name__: value for value in (
    abs, bool, dict, float, int, isinstance, len, max, min, round, str, KeyError, ValueError, TypeError,
)}
METHODS = {"casefold", "get", "isascii", "items", "keys", "lower", "upper", "values"}
SYNTAX = (ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Return, ast.If, ast.Assign, ast.Expr,
          ast.Name, ast.Constant, ast.Subscript, ast.Dict, ast.Tuple, ast.List, ast.Set, ast.Attribute,
          ast.Call, ast.keyword, ast.BinOp, ast.UnaryOp, ast.BoolOp, ast.Compare, ast.IfExp, ast.Raise,
          ast.operator, ast.unaryop, ast.boolop, ast.cmpop, ast.expr_context, ast.alias)


def candidate_tree(path, source):
    if len(source) > 8192:
        raise ValueError("Candidate module exceeds the worker's limit")
    tree = ast.parse(source, filename=path)
    imports = [node for node in tree.body if isinstance(node, ast.ImportFrom)]
    if any(path != "temperature.py" or node.level or node.module != "unit_factors"
           or [(item.name, item.asname) for item in node.names] != [("scale_and_offset", None)] for node in imports):
        raise ValueError("Only the declared helper import is supported")
    tree.body = [node for node in tree.body if not isinstance(node, ast.ImportFrom)]
    if any(not isinstance(node, (ast.Assign, ast.FunctionDef)) and not (
            isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str))
           for node in tree.body):
        raise ValueError("Unsupported module declaration")
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    entry, signature = ENTRIES[path]
    if entry not in functions or tuple(arg.arg for arg in functions[entry].args.args) != signature:
        raise ValueError("Public entry point changed")
    allowed_calls = set(BUILTINS) | set(functions) | ({"scale_and_offset"} if imports else set())
    for node in ast.walk(tree):
        if not isinstance(node, SYNTAX) or isinstance(node, (ast.Pow, ast.LShift, ast.RShift)):
            raise ValueError("Unsupported Python syntax")
        name = node.id if isinstance(node, ast.Name) else node.arg if isinstance(node, ast.arg) else (
            node.name if isinstance(node, ast.FunctionDef) else "")
        if "__" in name:
            raise ValueError("Unsupported identifier")
        if isinstance(node, ast.Attribute) and (node.attr not in METHODS or not isinstance(node.ctx, ast.Load)):
            raise ValueError("Unsupported attribute access")
        if isinstance(node, ast.Call) and (not isinstance(node.func, (ast.Name, ast.Attribute)) or
                isinstance(node.func, ast.Name) and node.func.id not in allowed_calls or
                any(keyword.arg is None for keyword in node.keywords)):
            raise ValueError("Unsupported call")
        if isinstance(node, ast.FunctionDef) and (
                node.decorator_list or getattr(node, "type_params", ()) or node.args.defaults
                or node.args.posonlyargs or node.args.kwonlyargs or node.args.vararg or node.args.kwarg):
            raise ValueError("Unsupported function signature")
    return tree


def main():
    data = json.loads(sys.stdin.buffer.read(65_537))
    if data["sources"].keys() != ENTRIES.keys():
        return 2
    try:
        trees = {path: candidate_tree(path, source) for path, source in data["sources"].items()}
        helper = {"__builtins__": BUILTINS.copy()}
        exec(compile(trees["unit_factors.py"], "unit_factors.py", "exec"), helper)
        main_module = {"__builtins__": BUILTINS.copy(), "scale_and_offset": helper["scale_and_offset"]}
        exec(compile(trees["temperature.py"], "temperature.py", "exec"), main_module)
        convert = main_module["convert_temperature"]
    except (SyntaxError, ArithmeticError, LookupError, TypeError, ValueError, NameError, RecursionError):
        return 2
    outputs = []
    for inputs in data["inputs"]:
        try:
            value = convert(*inputs)
            if type(value) not in {int, float} or not isfinite(value):
                raise ValueError("Expected a finite temperature")
        except (ArithmeticError, LookupError, TypeError, ValueError, NameError, RecursionError) as error:
            frames = [{"path": frame.f_code.co_filename, "line": line}
                      for frame, line in walk_tb(error.__traceback__) if frame.f_code.co_filename in ENTRIES]
            outputs.append({"value": None, "error_type": type(error).__name__, "frame": frames[-1] if frames else None})
        else:
            outputs.append({"value": value, "error_type": None, "frame": None})
    sys.stdout.write(json.dumps(outputs, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
