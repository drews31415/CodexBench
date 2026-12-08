"""Run pinned public tests with candidate modules in separate, restricted namespaces."""

import ast
import __future__
from hashlib import sha256
import json
from pathlib import PurePosixPath
import sys
from traceback import walk_tb
from types import FunctionType, ModuleType


def value_type(value):
    return type(value)


BUILTINS = {value.__name__: value for value in (
    all, any, bool, dict, enumerate, int, isinstance, len, list, max, min, range, reversed,
    set, sorted, str, sum, tuple, zip, KeyError, TypeError, ValueError,
)}
BUILTINS["type"] = value_type
METHODS = {"append", "copy", "extend", "get", "items", "keys", "setdefault", "values"}
SYNTAX = (
    ast.Module, ast.FunctionDef, ast.arguments, ast.arg, ast.Assign, ast.AnnAssign, ast.AugAssign,
    ast.Return, ast.If, ast.For, ast.Try, ast.ExceptHandler, ast.Continue, ast.Break, ast.Pass,
    ast.Raise, ast.Assert, ast.Expr, ast.Name, ast.Constant, ast.Subscript, ast.Slice, ast.Attribute,
    ast.List, ast.Tuple, ast.Dict, ast.Set, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp,
    ast.comprehension, ast.Call, ast.keyword, ast.BoolOp, ast.BinOp, ast.UnaryOp, ast.Compare, ast.IfExp,
    ast.operator, ast.boolop, ast.unaryop, ast.cmpop, ast.expr_context,
)


class UnreviewedSource(ValueError):
    pass


def candidate_code(path, source, libraries):
    tree = ast.parse(source, filename=path)
    imports = {}
    statements = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            if node.level or node.module not in libraries:
                raise UnreviewedSource("Only imports from the declared helper module are supported")
            for alias in node.names:
                name = alias.asname or alias.name
                if "__" in name or alias.name not in libraries[node.module]:
                    raise UnreviewedSource("Expected an import of a declared helper function")
                imports[name] = libraries[node.module][alias.name]
            continue
        if isinstance(node, ast.Assign) and all(isinstance(target, ast.Name) for target in node.targets):
            ast.literal_eval(node.value)
        elif not (isinstance(node, ast.FunctionDef) or
                  isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)):
            raise UnreviewedSource("Expected a function, literal constant or module docstring")
        statements.append(node)
    tree.body = statements
    for node in ast.walk(tree):
        if not isinstance(node, SYNTAX) or isinstance(node, (ast.Pow, ast.LShift, ast.RShift)):
            raise UnreviewedSource("Unsupported candidate syntax")
        if isinstance(node, (ast.Name, ast.arg, ast.FunctionDef)):
            name = node.id if isinstance(node, ast.Name) else node.arg if isinstance(node, ast.arg) else node.name
            if "__" in name:
                raise UnreviewedSource("Unsupported candidate identifier")
        if isinstance(node, ast.Attribute) and (node.attr not in METHODS or not isinstance(node.ctx, ast.Load)):
            raise UnreviewedSource("Unsupported attribute")
        if isinstance(node, ast.FunctionDef) and (
                node.decorator_list or node.args.defaults or any(node.args.kw_defaults)
                or getattr(node, "type_params", ())):
            raise UnreviewedSource("Unsupported function declaration")
        if isinstance(node, ast.Call) and not isinstance(node.func, (ast.Name, ast.Attribute)):
            raise UnreviewedSource("Unsupported call target")
    defined = {node.name for node in statements if isinstance(node, ast.FunctionDef)}
    return compile(tree, path, "exec", flags=__future__.annotations.compiler_flag), imports, defined


def load_modules(sources, modules, entry):
    libraries = {}
    for path in modules:
        name = PurePosixPath(path).stem
        if name in sys.modules or name in sys.stdlib_module_names:
            raise UnreviewedSource("Candidate module shadows the Python runtime")
        code, imports, defined = candidate_code(path, sources[path], libraries)
        module = ModuleType(name)
        module.__dict__.update({"__builtins__": BUILTINS.copy(), **imports})
        exec(code, module.__dict__)
        libraries[name] = {symbol: module.__dict__[symbol] for symbol in defined
                           if isinstance(module.__dict__[symbol], FunctionType)}
        sys.modules[name] = module
    if entry not in libraries[name]:
        raise UnreviewedSource("Public entry point is missing")


def main():
    raw = sys.stdin.buffer.read(32_769)
    if len(raw) > 32_768:
        return 2
    payload = json.loads(raw)
    files = payload["files"]
    try:
        load_modules(files, payload["modules"], payload["entry"])
    except (SyntaxError, ValueError, TypeError, RecursionError):
        return 2

    test_path = payload["test_path"]
    tests = {}
    exec(compile(files[test_path], test_path, "exec"), tests)
    test_name = payload["test_name"]
    try:
        tests[test_name]()
    except Exception as error:
        frames = [
            {"path": path, "line": line, "sha256": sha256(files[path].encode("utf-8")).hexdigest()}
            for frame, line in walk_tb(error.__traceback__)
            if (path := frame.f_code.co_filename) in files
        ]
        observed = {"error_type": type(error).__name__, "frames": frames}
    else:
        observed = {"error_type": None, "frames": []}
    sys.stdout.write(json.dumps(observed))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
