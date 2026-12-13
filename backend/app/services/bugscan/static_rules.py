"""Static bug detection: reads the code without running it.

Two sources:
* pyflakes (free, standard Python checker): undefined names, names used before assignment, duplicate
  dictionary keys, `assert (x, "msg")` that is always true, `is` comparisons with literals, ...
* Fix Delivery's own bug-pattern rules (AST): shared nested data after a shallow copy, mutable default
  arguments, results of string methods thrown away, coroutines called without await, errors silently
  swallowed, return/break inside finally, float equality, `== None`.

Each finding: {rule, title, severity, category, file, line, code, message, fix_hint, confidence}.
"""
from __future__ import annotations

import ast
from pathlib import Path

SKIP_DIRS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".deps", "_fd_twin", "build", "dist",
             ".tox", ".mypy_cache", ".pytest_cache", "site-packages", "migrations"}
MAX_FILES = 400


def python_files(root: Path) -> list[Path]:
    out = []
    for p in sorted(root.rglob("*.py")):
        rel = p.relative_to(root)
        if any(part in SKIP_DIRS or part.startswith(".") for part in rel.parts[:-1]):
            continue
        out.append(p)
        if len(out) >= MAX_FILES:
            break
    return out


def is_test_file(rel: str) -> bool:
    parts = rel.split("/")
    return any(p in ("tests", "test") for p in parts[:-1]) or parts[-1].startswith("test_") or parts[-1] == "conftest.py"


def _line(src: list[str], n: int) -> str:
    return src[n - 1].strip()[:200] if 0 < n <= len(src) else ""


# ------------------------------------------------------------------------------------------------- pyflakes
PYFLAKES_RULES = {
    "UndefinedName": ("PF-UNDEFINED", "Undefined name", "high", "Crashes with NameError when this line runs.",
                      "Define or import the name, or fix the spelling."),
    "UndefinedLocal": ("PF-UNDEF-LOCAL", "Local variable used before assignment", "high",
                       "Crashes with UnboundLocalError on this path.", "Assign the variable on every path before using it."),
    "UndefinedExport": ("PF-UNDEF-EXPORT", "__all__ lists a name that does not exist", "medium", "", "Remove it or define it."),
    "MultiValueRepeatedKeyLiteral": ("PF-DUP-KEY", "Duplicate key with different values in a dict literal", "high",
                                     "Only the last value is kept; the earlier one is silently lost.", "Remove or rename one key."),
    "AssertTuple": ("PF-ASSERT-TUPLE", "assert on a tuple is always true", "high",
                    "The check never fails, so the bug it guards against goes unnoticed.", "Write `assert cond, \"message\"` without brackets."),
    "IsLiteral": ("PF-IS-LITERAL", "`is` used to compare with a literal", "medium",
                  "`is` checks identity, not equality; the result depends on the interpreter.", "Use `==` / `!=`."),
    "RedefinedWhileUnused": ("PF-REDEFINED", "Name redefined before it was used", "medium",
                             "The first definition is dead code; often a copy-paste mistake (e.g. two functions with one name).",
                             "Rename or remove one definition."),
    "FStringMissingPlaceholders": ("PF-FSTRING", "f-string without placeholders", "low",
                                   "Often a forgotten {variable}.", "Add the placeholder or drop the f prefix."),
    "PercentFormatMissingArgument": ("PF-FORMAT", "%-format string is missing an argument", "high", "Crashes with TypeError.", "Pass every argument."),
    "StringDotFormatMissingArgument": ("PF-FORMAT", ".format() is missing an argument", "high", "Crashes with KeyError/IndexError.", "Pass every argument."),
    "DuplicateArgument": ("PF-DUP-ARG", "Duplicate argument name in a function", "high", "SyntaxError at import.", "Rename one argument."),
    "ReturnOutsideFunction": ("PF-RETURN", "return outside a function", "high", "SyntaxError.", "Move it into a function."),
    "UnusedVariable": ("PF-UNUSED-VAR", "Local variable assigned but never used", "low",
                       "Often a sign that the value was meant to be returned or used.", "Use it or remove it."),
}


def pyflakes_findings(root: Path, files: list[Path]) -> tuple[list[dict], bool]:
    try:
        from pyflakes import checker
    except ImportError:
        return [], False
    out = []
    for p in files:
        rel = p.relative_to(root).as_posix()
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text, filename=rel)
        except (SyntaxError, ValueError) as e:
            out.append(_f("SYNTAX", "Syntax error: the file cannot be imported", "critical", "crash", rel,
                          getattr(e, "lineno", 1) or 1, "", str(e), "Fix the syntax error.", 1.0))
            continue
        src = text.splitlines()
        w = checker.Checker(tree, filename=rel)
        for m in w.messages:
            kind = type(m).__name__
            if kind not in PYFLAKES_RULES:
                continue
            if kind == "UnusedVariable" and is_test_file(rel):
                continue
            rule, title, sev, why, hint = PYFLAKES_RULES[kind]
            msg = m.message % m.message_args
            out.append(_f(rule, title, sev, "correctness", rel, m.lineno, _line(src, m.lineno),
                          f"{msg}. {why}".strip(), hint, 0.9 if sev == "high" else 0.7))
    return out, True


# ------------------------------------------------------------------------------------------------- own rules
STR_METHODS = {"replace", "strip", "lstrip", "rstrip", "upper", "lower", "title", "capitalize", "format", "zfill",
               "casefold", "swapcase", "removeprefix", "removesuffix", "ljust", "rjust", "center", "expandtabs"}


def _has_nested_mutable(node: ast.AST) -> bool:
    if isinstance(node, ast.Dict):
        return any(isinstance(v, (ast.List, ast.Dict, ast.Set, ast.ListComp, ast.DictComp)) or
                   (isinstance(v, ast.Call) and isinstance(v.func, ast.Name) and v.func.id in ("list", "dict", "set"))
                   for v in node.values)
    if isinstance(node, ast.List):
        return any(isinstance(v, (ast.List, ast.Dict, ast.Set)) for v in node.elts)
    return False


def own_findings(root: Path, files: list[Path]) -> list[dict]:
    out = []
    for p in files:
        rel = p.relative_to(root).as_posix()
        if is_test_file(rel):
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
            tree = ast.parse(text)
        except (SyntaxError, ValueError):
            continue
        src = text.splitlines()
        templates = {}
        for node in tree.body:
            if isinstance(node, (ast.Assign, ast.AnnAssign)):
                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                if node.value is not None and _has_nested_mutable(node.value):
                    for t in targets:
                        if isinstance(t, ast.Name):
                            templates[t.id] = node.lineno
        async_defs = {n.name for n in ast.walk(tree) if isinstance(n, ast.AsyncFunctionDef)}
        awaited: set[int] = {id(n.value) for n in ast.walk(tree) if isinstance(n, ast.Await)}
        for n in ast.walk(tree):
            # 1. shallow copy of a module-level template that contains lists/dicts
            if isinstance(n, ast.Call):
                arg = None
                f = n.func
                if isinstance(f, ast.Name) and f.id in ("dict", "list") and len(n.args) == 1:
                    arg = n.args[0]
                elif isinstance(f, ast.Attribute) and f.attr == "copy" and not n.args:
                    arg = f.value
                elif isinstance(f, ast.Attribute) and f.attr == "copy" and isinstance(f.value, ast.Name) \
                        and f.value.id == "copy" and len(n.args) == 1:
                    arg = n.args[0]
                if isinstance(arg, ast.Name) and arg.id in templates:
                    out.append(_f("FD-SHALLOW-COPY", "Shallow copy of a template with nested lists/dicts", "high",
                                  "shared-state", rel, n.lineno, _line(src, n.lineno),
                                  f"`{arg.id}` (line {templates[arg.id]}) contains lists or dicts. A shallow copy shares "
                                  "them, so a change made for one record appears in every record created from it.",
                                  f"Use copy.deepcopy({arg.id}).", 0.85))
                # 2. string method result thrown away
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Attribute):
                fa = n.value.func
                if fa.attr in STR_METHODS and isinstance(fa.value, (ast.Name, ast.Attribute, ast.Subscript, ast.Constant)):
                    out.append(_f("FD-RESULT-DISCARDED", f"Result of .{fa.attr}() is thrown away", "high", "logic", rel,
                                  n.lineno, _line(src, n.lineno),
                                  "Strings cannot be changed in place; this line has no effect.",
                                  f"Assign it: x = x.{fa.attr}(...)", 0.9))
            # 3. coroutine called without await
            if isinstance(n, ast.Expr) and isinstance(n.value, ast.Call) and isinstance(n.value.func, ast.Name) \
                    and n.value.func.id in async_defs and id(n.value) not in awaited:
                out.append(_f("FD-NO-AWAIT", "Async function called without await", "high", "logic", rel, n.lineno,
                              _line(src, n.lineno), "The coroutine is created but never runs.",
                              f"Write `await {n.value.func.id}(...)`.", 0.9))
            # 8. cache key that leaves out the record's own id (two different records share one cache entry)
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and "key" in n.name.lower() and n.args.args:
                params = {a.arg for a in n.args.args}
                used: dict[str, set] = {}
                for m in ast.walk(n):
                    if isinstance(m, ast.Subscript) and isinstance(m.value, ast.Name) and m.value.id in params \
                            and isinstance(m.slice, ast.Constant) and isinstance(m.slice.value, str):
                        used.setdefault(m.value.id, set()).add(m.slice.value)
                for obj, keys in used.items():
                    ids_in_file = {m.slice.value for m in ast.walk(tree) if isinstance(m, ast.Subscript)
                                   and isinstance(m.value, ast.Name) and m.value.id == obj
                                   and isinstance(m.slice, ast.Constant) and m.slice.value in ("id", "pk", "uuid")}
                    if ids_in_file and not ids_in_file & keys:
                        ident = sorted(ids_in_file)[0]
                        test = _cache_key_test(rel, n.name, obj, sorted(keys), ident) \
                            if len(n.args.args) == 1 and not n.name.startswith("__") else ""
                        f = _f("FD-CACHE-KEY", "Cache/lookup key does not identify the record", "high",
                                      "data-mix-up", rel, n.lineno, _line(src, n.lineno),
                                      f"{n.name}() builds the key from {', '.join(sorted(keys))} but not from "
                                      f"{obj}['{ident}'], so two different records can get the same key and one "
                                      "user can be shown another record's data.",
                                      f"Include {obj}['{ident}'] in the key.", 0.75)
                        if test:
                            f["fixable"] = True
                            f["repro_test"] = test
                            f["issue"] = {"title": f"{n.name}() gives two different records the same key",
                                          "category": "runtime", "severity": "high", "error_log": "",
                                          "repro_test": test,
                                          "description": f["message"] + " (found by Bug scan; the failing test was "
                                                                        "generated automatically)."}
                        out.append(f)
            # 4. mutable default argument
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                for d in n.args.defaults + [k for k in n.args.kw_defaults if k is not None]:
                    if isinstance(d, (ast.List, ast.Dict, ast.Set)) or (
                            isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id in ("list", "dict", "set")
                            and not d.args):
                        out.append(_f("FD-MUTABLE-DEFAULT", "Mutable default argument", "medium", "shared-state", rel,
                                      n.lineno, _line(src, n.lineno),
                                      f"The default of {n.name}() is created once and shared by every call, so data "
                                      "leaks between calls.", "Default to None and create the list/dict inside the function.", 0.8))
                        break
            # 5. errors silently swallowed
            if isinstance(n, ast.ExceptHandler):
                broad = n.type is None or (isinstance(n.type, ast.Name) and n.type.id in ("Exception", "BaseException"))
                silent = len(n.body) == 1 and (isinstance(n.body[0], (ast.Pass, ast.Continue)) or (
                    isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)))
                if broad and silent:
                    out.append(_f("FD-SWALLOWED-ERROR", "Error silently ignored", "medium", "error-handling", rel,
                                  n.lineno, _line(src, n.lineno),
                                  "Every error in the try block is hidden, so failures look like success.",
                                  "Catch the specific exception and log or handle it.", 0.75))
            # 6. return / break / continue inside finally
            if isinstance(n, ast.Try) and n.finalbody:
                for s in ast.walk(ast.Module(body=n.finalbody, type_ignores=[])):
                    if isinstance(s, (ast.Return, ast.Break, ast.Continue)):
                        out.append(_f("FD-FINALLY-EXIT", "return/break inside finally hides errors", "medium",
                                      "error-handling", rel, s.lineno, _line(src, s.lineno),
                                      "An exception raised in the try block is silently discarded.",
                                      "Move the return out of the finally block.", 0.85))
                        break
            # 7. == None / != None ; float equality
            if isinstance(n, ast.Compare):
                for op, right in zip(n.ops, n.comparators):
                    if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(right, ast.Constant) and right.value is None:
                        out.append(_f("FD-EQ-NONE", "Comparison with None using == / !=", "low", "correctness", rel,
                                      n.lineno, _line(src, n.lineno), "Objects can override ==, giving wrong answers.",
                                      "Use `is None` / `is not None`.", 0.6))
                    if isinstance(op, (ast.Eq, ast.NotEq)) and isinstance(right, ast.Constant) and isinstance(right.value, float):
                        out.append(_f("FD-FLOAT-EQ", "Exact equality on a float", "medium", "logic", rel, n.lineno,
                                      _line(src, n.lineno), "Floating-point results are rarely exactly equal (0.1 + 0.2 != 0.3).",
                                      "Use math.isclose() or compare with a tolerance.", 0.7))
    return out


def _sample(key: str, n: int) -> str:
    k = key.lower()
    if k.endswith(("_at", "date", "time", "_on")) or k in ("created", "updated", "timestamp", "day"):
        return repr("2026-12-01T09:00:00")
    if k == "id" or k.endswith("_id") or k in ("pk", "uuid"):
        return str(n)
    return repr(f"{key}-sample")


def _cache_key_test(rel: str, func: str, obj: str, keys: list[str], ident: str) -> str:
    """A pytest test proving the bug: two records equal in every field the key uses, but with different ids."""
    module = rel[:-3].replace("/", ".")
    if module.endswith(".__init__"):
        module = module[: -len(".__init__")]
    fields = ", ".join(f"{k!r}: {_sample(k, 1)}" for k in keys + [ident])
    return (f"from {module} import {func}\n\n\n"
            f"def test_{func.strip('_')}_identifies_the_record():\n"
            f"    first = {{{fields}}}\n"
            f"    second = dict(first, {ident}=2)  # a different record with the same other fields\n"
            f"    assert {func}(first) != {func}(second)\n")


def _f(rule, title, severity, category, file, line, code, message, fix_hint, confidence) -> dict:
    return {"source": "static", "rule": rule, "title": title, "severity": severity, "category": category,
            "file": file, "line": int(line or 1), "code": code, "message": message, "fix_hint": fix_hint,
            "confidence": confidence, "fixable": False}


def static_scan(root: Path) -> dict:
    files = python_files(root)
    pf, pf_ok = pyflakes_findings(root, files)
    own = own_findings(root, files)
    seen, findings = set(), []
    for f in pf + own:
        k = (f["rule"], f["file"], f["line"])
        if k not in seen:
            seen.add(k)
            findings.append(f)
    return {"files": len(files), "findings": findings,
            "tools": ["pyflakes"] * pf_ok + ["Fix Delivery bug patterns"]}
