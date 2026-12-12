"""Local stand-in for the onboard Python-subset VM.

`lint(source)` statically enforces the grammar restrictions from the flight-VM
ICD so compile errors are caught for $0; `load(source, entry)` executes the
program in a sandboxed namespace exposing the same builtins as the server.
"""
import ast
import math

MAX_SOURCE_BYTES = 24576

_FORBIDDEN = (ast.Lambda, ast.ClassDef, ast.Try, ast.With, ast.Global, ast.Nonlocal,
              ast.Delete, ast.Assert, ast.Yield, ast.YieldFrom, ast.Await,
              ast.AsyncFunctionDef, ast.ImportFrom, ast.ListComp, ast.DictComp,
              ast.SetComp, ast.GeneratorExp, ast.Starred, ast.JoinedStr, ast.Set,
              ast.Raise, ast.Is, ast.IsNot, ast.MatMult, ast.BitAnd, ast.BitOr,
              ast.BitXor, ast.LShift, ast.RShift, ast.Invert, ast.NamedExpr)
_BAD_AUG = (ast.FloorDiv, ast.Mod, ast.Pow)

BUILTINS = {
    "abs": abs, "fabs": math.fabs, "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos,
    "tan": math.tan, "asin": math.asin, "acos": math.acos, "atan": math.atan,
    "atan2": math.atan2, "hypot": math.hypot, "exp": math.exp, "log": math.log,
    "log10": math.log10, "pow": pow, "floor": math.floor, "ceil": math.ceil,
    "round": round, "radians": math.radians, "degrees": math.degrees,
    "clamp": lambda x, lo, hi: max(lo, min(hi, x)), "min": min, "max": max, "sum": sum,
    "len": len, "int": int, "float": float, "bool": bool, "isnan": math.isnan,
    "isinf": math.isinf, "range": range, "True": True, "False": False, "None": None,
}
ALLOWED_NAMES = set(BUILTINS) | {"math"}


def lint(source, entry="step"):
    """Return a list of problems (empty == OK)."""
    problems = []
    if len(source.encode()) > MAX_SOURCE_BYTES:
        problems.append(f"source is {len(source.encode())} bytes > {MAX_SOURCE_BYTES}")
    try:
        tree = ast.parse(source)
    except SyntaxError as e:
        return [f"syntax error line {e.lineno}: {e.msg}"]
    funcs = set()
    for node in ast.walk(tree):
        ln = getattr(node, "lineno", "?")
        if isinstance(node, _FORBIDDEN):
            problems.append(f"line {ln}: unsupported construct {type(node).__name__}")
        if isinstance(node, ast.AugAssign) and isinstance(node.op, _BAD_AUG):
            problems.append(f"line {ln}: unsupported augmented operator")
        if isinstance(node, ast.Import):
            for a in node.names:
                if a.name != "math" or a.asname:
                    problems.append(f"line {ln}: only 'import math' is allowed")
        if isinstance(node, ast.FunctionDef):
            funcs.add(node.name)
            if node.args.defaults or node.args.kwonlyargs or node.args.vararg or node.args.kwarg:
                problems.append(f"line {ln}: only plain positional parameters are used here")
            if node.decorator_list:
                problems.append(f"line {ln}: decorators unsupported")
        if isinstance(node, ast.Attribute):
            ok = (isinstance(node.value, ast.Name) and node.value.id == "math") or node.attr == "get"
            if not ok:
                problems.append(f"line {ln}: attribute .{node.attr} unsupported (only d.get / math.*)")
        if isinstance(node, ast.Call) and node.keywords:
            problems.append(f"line {ln}: keyword arguments unsupported")
        if isinstance(node, ast.Constant) and isinstance(node.value, (bytes, complex)):
            problems.append(f"line {ln}: unsupported literal")
        if isinstance(node, ast.Tuple):
            problems.append(f"line {ln}: tuples unsupported (use lists)")
    if entry not in funcs:
        problems.append(f"missing entry point def {entry}(telem, mem)")
    return problems


def load(source, entry="step"):
    problems = lint(source, entry)
    if problems:
        raise ValueError("flight software rejected: " + "; ".join(problems))

    def _imp(name, *a, **k):
        if name == "math":
            return math
        raise ImportError(name)

    ns = {"__builtins__": dict(BUILTINS, __import__=_imp), "math": math}
    exec(compile(source, f"<{entry}>", "exec"), ns)
    return ns[entry]
