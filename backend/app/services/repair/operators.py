"""Fix operators for the built-in repair engine.

Each operator looks at the suspicious lines found by Bug Region Isolation and proposes one small,
well-known kind of correction (a "fix pattern"). Nothing here runs customer code: candidates are produced
by reading the syntax tree, and every candidate is later tested in the Error Twin.

Edits are made on the original text (not by re-printing the syntax tree), so a fix keeps the file's own
formatting, quotes and comments, and the diff shows only the changed characters.

The fix patterns come from the automated program repair literature (e.g. GenProg, PAR, TBar) and from the
Orthogonal Defect Classification (ODC) defect types; CWE ids are given only where the pattern matches one.
"""
from __future__ import annotations

import ast
import builtins
import re
from dataclasses import dataclass

BUILTIN_NAMES = set(dir(builtins))


@dataclass
class Pattern:
    key: str
    title: str          # short name shown to the customer
    odc: str            # ODC defect type (Assignment, Checking, Algorithm, Function, Interface)
    cwe: str            # "CWE-193" or ""
    cwe_name: str
    cost: int           # lower = tried first (more specific, less risky)
    why: str            # generic, always-true explanation of the defect class


PATTERNS: dict[str, Pattern] = {p.key: p for p in [
    Pattern("shallow_copy", "Shared nested data after a shallow copy", "Assignment", "", "", 1,
            "A shallow copy (dict(x), list(x), x.copy(), copy.copy(x)) copies only the outer container: nested "
            "lists and dicts stay shared, so a change made through one copy appears in every other copy. "
            "copy.deepcopy gives each copy its own nested objects."),
    Pattern("mutable_default", "Mutable default argument", "Assignment", "", "", 1,
            "Python creates a default value such as [] or {} once, when the function is defined, and reuses it "
            "on every call, so data leaks from one call into the next. Defaulting to None and creating a new "
            "object inside the function fixes this."),
    Pattern("wrong_key", "Wrong field or key used", "Assignment", "", "", 2,
            "The code reads or builds a value from the wrong field of a record. Using the intended field "
            "makes the value identify the right item."),
    Pattern("comparison", "Wrong comparison operator", "Checking", "CWE-697", "Incorrect Comparison", 2,
            "A condition used the wrong comparison operator, so it accepted or rejected the wrong values."),
    Pattern("boolean", "Wrong boolean operator", "Checking", "CWE-480", "Use of Incorrect Operator", 2,
            "A condition combined its parts with the wrong boolean operator (and / or)."),
    Pattern("off_by_one", "Off-by-one boundary", "Checking", "CWE-193", "Off-by-one Error", 3,
            "A boundary value was one too high or one too low, so the first or last item was handled wrongly."),
    Pattern("arithmetic", "Wrong arithmetic operator", "Algorithm", "CWE-682", "Incorrect Calculation", 3,
            "A calculation used the wrong arithmetic operator, so it produced the wrong result."),
    Pattern("negation", "Inverted condition", "Checking", "CWE-480", "Use of Incorrect Operator", 4,
            "A condition was inverted, so the branch ran in exactly the wrong cases."),
    Pattern("constant", "Wrong boolean constant", "Assignment", "", "", 4,
            "A flag was set to the opposite value of what the logic needs."),
    Pattern("swap_args", "Arguments passed in the wrong order", "Interface", "CWE-683",
            "Function Call With Incorrect Order of Arguments", 6,
            "Two arguments were passed to a function in the wrong order."),
    Pattern("wrong_variable", "Wrong variable used", "Assignment", "", "", 6,
            "The code used a different variable from the one the logic needs."),
    Pattern("zero_division", "Division without a zero check", "Checking", "CWE-369", "Divide By Zero", 2,
            "The code divides by a value that can be zero, which crashes the program. The fix returns 0 for that "
            "case instead of crashing."),
    Pattern("none_check", "Missing not-found / None check", "Checking", "CWE-476", "NULL Pointer Dereference", 3,
            "A lookup can return None (nothing found), and the code used the result without checking, which "
            "crashes. The fix checks for None first and answers 'not found' instead."),
    Pattern("return_value", "Wrong value returned", "Assignment", "", "", 5,
            "The function returned the wrong value, so its callers received a result they did not expect."),
    Pattern("missing_statement", "Missing statement", "Algorithm", "", "", 7,
            "A step the logic needs was missing. The engine reuses a statement written elsewhere in the same "
            "code (most fixes reuse code the project already contains)."),
]}


@dataclass
class Candidate:
    file: str
    line: int
    function: str
    pattern: str
    before: str          # the original fragment
    after: str           # the replacement fragment
    new_source: str      # the whole file after the change
    score: float = 0.0   # suspiciousness of the line (from Bug Region Isolation)
    extra_cost: int = 0  # ranking among alternatives at the same place
    inverting: bool = False  # reverses a condition / flag: a common way to "pass" a test without fixing the bug

    @property
    def info(self) -> Pattern:
        return PATTERNS[self.pattern]

    @property
    def tier(self) -> int:
        """1 = precise fix patterns, 2 = patterns that invert behaviour (tried only after all precise ones)."""
        return 2 if self.inverting or self.info.cost >= 4 else 1

    def sort_key(self) -> tuple:
        return (self.tier, -round(self.score, 4), self.info.cost, self.extra_cost, self.line)

    def describe(self) -> str:
        return f"{self.file}:{self.line} ({self.function}) `{self.before}` -> `{self.after}`"


# ------------------------------------------------------------------------------------------------- text helpers
class Source:
    def __init__(self, text: str):
        self.text = text
        self.lines = text.splitlines(keepends=True)
        self.starts = [0]
        for ln in self.lines:
            self.starts.append(self.starts[-1] + len(ln))

    def off(self, lineno: int, col_bytes: int) -> int:
        line = self.lines[lineno - 1] if lineno - 1 < len(self.lines) else ""
        return self.starts[lineno - 1] + len(line.encode("utf-8")[:col_bytes].decode("utf-8", "ignore"))

    def span(self, node: ast.AST) -> tuple[int, int]:
        return self.off(node.lineno, node.col_offset), self.off(node.end_lineno, node.end_col_offset)

    def seg(self, node: ast.AST) -> str:
        a, b = self.span(node)
        return self.text[a:b]

    def replace(self, a: int, b: int, new: str) -> str:
        return self.text[:a] + new + self.text[b:]


def _parses(text: str) -> bool:
    try:
        ast.parse(text)
        return True
    except SyntaxError:
        return False


def _simple(node: ast.AST) -> bool:
    return isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.Call, ast.Constant))


def _paren(src: str, node: ast.AST) -> str:
    return src if _simple(node) else f"({src})"


# --------------------------------------------------------------------------------------------- operator tables
CMP_TXT = {ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">=", ast.Eq: "==", ast.NotEq: "!=",
           ast.Is: "is", ast.IsNot: "is not", ast.In: "in", ast.NotIn: "not in"}
CMP_RX = {ast.Lt: r"(?<![<>=!])<(?![<=])", ast.LtE: r"<=", ast.Gt: r"(?<![<>=!-])>(?![>=])", ast.GtE: r">=",
          ast.Eq: r"==", ast.NotEq: r"!=", ast.Is: r"\bis\b(?!\s+not\b)", ast.IsNot: r"\bis\s+not\b",
          ast.In: r"(?<!not )\bin\b", ast.NotIn: r"\bnot\s+in\b"}
CMP_SWAP = {ast.Lt: [ast.LtE, ast.Gt], ast.LtE: [ast.Lt, ast.GtE], ast.Gt: [ast.GtE, ast.Lt],
            ast.GtE: [ast.Gt, ast.LtE], ast.Eq: [ast.NotEq], ast.NotEq: [ast.Eq], ast.Is: [ast.IsNot],
            ast.IsNot: [ast.Is], ast.In: [ast.NotIn], ast.NotIn: [ast.In]}
CMP_OFF_BY_ONE = {(ast.Lt, ast.LtE), (ast.LtE, ast.Lt), (ast.Gt, ast.GtE), (ast.GtE, ast.Gt)}

BIN_TXT = {ast.Add: "+", ast.Sub: "-", ast.Mult: "*", ast.Div: "/", ast.FloorDiv: "//", ast.Mod: "%"}
BIN_RX = {ast.Add: r"(?<![+=])\+(?![+=])", ast.Sub: r"(?<![-=])-(?![-=>])", ast.Mult: r"(?<!\*)\*(?![*=])",
          ast.Div: r"(?<!/)/(?![/=])", ast.FloorDiv: r"//(?!=)", ast.Mod: r"%(?!=)"}
BIN_SWAP = {ast.Add: [ast.Sub], ast.Sub: [ast.Add], ast.Mult: [ast.Div], ast.Div: [ast.FloorDiv, ast.Mult],
            ast.FloorDiv: [ast.Div]}


def _gap_swap(src: Source, left: ast.AST, right: ast.AST, rx: str, new_txt: str) -> tuple[str, str, str] | None:
    """Replace the single operator token between two operands. Returns (new_source, before, after)."""
    a = src.span(left)[1]
    b = src.span(right)[0]
    gap = src.text[a:b]
    hits = list(re.finditer(rx, gap))
    if len(hits) != 1 or "#" in gap:
        return None
    h = hits[0]
    new = src.replace(a + h.start(), a + h.end(), new_txt)
    return new, h.group(0), new_txt


# --------------------------------------------------------------------------------------------- candidate maker
class _Maker:
    def __init__(self, rel: str, text: str, line_scores: dict[int, float]):
        self.rel = rel
        self.src = Source(text)
        self.tree = ast.parse(text)
        self.scores = line_scores
        self.out: list[Candidate] = []
        self.seen: set[str] = set()
        self._parents: dict[ast.AST, ast.AST] = {}
        for p in ast.walk(self.tree):
            for c in ast.iter_child_nodes(p):
                self._parents[c] = p
        self._funcs = [n for n in ast.walk(self.tree) if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))]

    # -- context
    def func_of(self, node: ast.AST) -> ast.AST | None:
        best = None
        ln = getattr(node, "lineno", 0)
        for f in self._funcs:
            if f.lineno <= ln <= (f.end_lineno or f.lineno):
                if best is None or f.lineno >= best.lineno:
                    best = f
        return best

    def func_name(self, node: ast.AST) -> str:
        f = self.func_of(node)
        return f.name if f else "<module>"

    def add(self, node: ast.AST, pattern: str, new_source: str, before: str, after: str, extra: int = 0,
            inverting: bool = False) -> None:
        if new_source == self.src.text or new_source in self.seen or not _parses(new_source):
            return
        self.seen.add(new_source)
        line = getattr(node, "lineno", 0)
        self.out.append(Candidate(self.rel, line, self.func_name(node), pattern, before.strip(), after.strip(),
                                  new_source, self.scores.get(line, 0.0), extra, inverting))

    def in_scope(self, node: ast.AST) -> bool:
        return getattr(node, "lineno", -1) in self.scores

    # -- operators
    def run(self) -> list[Candidate]:
        for node in ast.walk(self.tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                self.mutable_default(node)
            if not self.in_scope(node):
                continue
            if isinstance(node, ast.Compare):
                self.comparison(node)
            elif isinstance(node, ast.BoolOp):
                self.boolean(node)
            elif isinstance(node, ast.BinOp):
                self.arithmetic(node)
                self.zero_division(node)
            elif isinstance(node, ast.Call):
                self.shallow_copy(node)
                self.swap_args(node)
                self.get_key(node)
            elif isinstance(node, ast.Dict):
                self.dict_unpack_copy(node)
            elif isinstance(node, ast.Subscript):
                self.subscript_key(node)
                self.index_off_by_one(node)
            elif isinstance(node, ast.Constant):
                self.constant(node)
            elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                self.remove_not(node)
            elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
                self.wrong_variable(node)
            if isinstance(node, (ast.If, ast.While, ast.IfExp)) and not isinstance(node.test, ast.UnaryOp):
                self.add_not(node)
            if isinstance(node, ast.Return):
                self.return_value(node)
        self.missing_statements()
        self.none_checks()
        return self.out

    def comparison(self, n: ast.Compare) -> None:
        operands = [n.left, *n.comparators]
        for i, op in enumerate(n.ops):
            for alt in CMP_SWAP.get(type(op), []):
                r = _gap_swap(self.src, operands[i], operands[i + 1], CMP_RX[type(op)], CMP_TXT[alt])
                if r:
                    boundary = (type(op), alt) in CMP_OFF_BY_ONE
                    self.add(n, "off_by_one" if boundary else "comparison", r[0], self.src.seg(n),
                             self._preview(n, r[0]), inverting=not boundary)

    def boolean(self, n: ast.BoolOp) -> None:
        old, new = ("and", "or") if isinstance(n.op, ast.And) else ("or", "and")
        text = self.src.text
        a, b = self.src.span(n)
        frag = text[a:b]
        # only the operators that join this BoolOp's own operands
        pieces, last = [], 0
        for left, right in zip(n.values, n.values[1:]):
            la = self.src.span(left)[1] - a
            rb = self.src.span(right)[0] - a
            gap = frag[la:rb]
            hits = list(re.finditer(rf"\b{old}\b", gap))
            if len(hits) != 1:
                return
            pieces.append(frag[last:la + hits[0].start()] + new)
            last = la + hits[0].end()
        new_frag = "".join(pieces) + frag[last:]
        self.add(n, "boolean", self.src.replace(a, b, new_frag), frag, new_frag)

    def arithmetic(self, n: ast.BinOp) -> None:
        if any(isinstance(x, (ast.JoinedStr, ast.List, ast.Tuple)) or
               (isinstance(x, ast.Constant) and isinstance(x.value, str)) for x in (n.left, n.right)):
            return
        for alt in BIN_SWAP.get(type(n.op), []):
            r = _gap_swap(self.src, n.left, n.right, BIN_RX[type(n.op)], BIN_TXT[alt])
            if r:
                self.add(n, "arithmetic", r[0], self.src.seg(n), self._preview(n, r[0]))

    def zero_division(self, n: ast.BinOp) -> None:
        if not isinstance(n.op, (ast.Div, ast.FloorDiv, ast.Mod)):
            return
        if isinstance(n.right, ast.Constant):
            return
        a, b = self.src.span(n)
        expr = self.src.seg(n)
        den = self.src.seg(n.right)
        new = f"({expr} if {_paren(den, n.right)} else 0)"
        self.add(n, "zero_division", self.src.replace(a, b, new), expr, new)

    def constant(self, n: ast.Constant) -> None:
        a, b = self.src.span(n)
        if isinstance(n.value, bool):
            new = "False" if n.value else "True"
            self.add(n, "constant", self.src.replace(a, b, new), self.src.seg(n), new)
        elif isinstance(n.value, int) and 0 <= n.value <= 10_000:
            parent = self._parents.get(n)
            if isinstance(parent, ast.UnaryOp):  # -1 etc.: leave the sign alone
                return
            for i, v in enumerate((n.value + 1, n.value - 1)):
                if v < 0:
                    continue
                self.add(n, "off_by_one", self.src.replace(a, b, str(v)), self.src.seg(n), str(v), extra=i)

    def index_off_by_one(self, n: ast.Subscript) -> None:
        targets = []
        sl = n.slice
        if isinstance(sl, ast.Slice):
            targets = [x for x in (sl.lower, sl.upper) if x is not None]
        elif not isinstance(sl, (ast.Constant, ast.Tuple)):
            targets = [sl]
        for t in targets:
            self._plus_minus_one(t)

    def _plus_minus_one(self, t: ast.AST) -> None:
        a, b = self.src.span(t)
        s = self.src.seg(t)
        if isinstance(t, ast.BinOp) and isinstance(t.op, (ast.Add, ast.Sub)) and \
                isinstance(t.right, ast.Constant) and t.right.value == 1:
            inner = self.src.seg(t.left)
            self.add(t, "off_by_one", self.src.replace(a, b, inner), s, inner)
            return
        if isinstance(t, (ast.Name, ast.Attribute, ast.Call, ast.Subscript)):
            for i, op in enumerate(("+", "-")):
                new = f"{s} {op} 1"
                self.add(t, "off_by_one", self.src.replace(a, b, new), s, new, extra=i)

    def shallow_copy(self, n: ast.Call) -> None:
        f = n.func
        arg = None
        if isinstance(f, ast.Name) and f.id in ("dict", "list", "set") and len(n.args) == 1 and not n.keywords:
            arg = n.args[0]
        elif isinstance(f, ast.Attribute) and f.attr == "copy" and not n.args and not n.keywords:
            if isinstance(f.value, ast.Name) and f.value.id == "copy":
                return
            arg = f.value
        elif isinstance(f, ast.Attribute) and f.attr == "copy" and isinstance(f.value, ast.Name) \
                and f.value.id == "copy" and len(n.args) == 1:
            arg = n.args[0]
        if arg is None or not isinstance(arg, (ast.Name, ast.Attribute, ast.Subscript)):
            return
        self._deepcopy(n, self.src.seg(arg))

    def dict_unpack_copy(self, n: ast.Dict) -> None:
        if len(n.keys) == 1 and n.keys[0] is None and isinstance(n.values[0], (ast.Name, ast.Attribute)):
            self._deepcopy(n, self.src.seg(n.values[0]))

    def _deepcopy(self, n: ast.AST, arg_src: str) -> None:
        a, b = self.src.span(n)
        new_expr = f"copy.deepcopy({arg_src})"
        text = self.src.replace(a, b, new_expr)
        text = _ensure_import_copy(text)
        if text is None:
            return
        self.add(n, "shallow_copy", text, self.src.seg(n), new_expr)

    def mutable_default(self, fn: ast.FunctionDef) -> None:
        span_lines = set(range(fn.lineno, (fn.end_lineno or fn.lineno) + 1))
        if not span_lines & set(self.scores):
            return
        args = fn.args
        pos = args.posonlyargs + args.args
        pairs = list(zip(pos[len(pos) - len(args.defaults):], args.defaults))
        pairs += [(a, d) for a, d in zip(args.kwonlyargs, args.kw_defaults) if d is not None]
        body = fn.body
        first = body[0]
        if isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str):
            if len(body) == 1:
                return
            first = body[1]
        if first.lineno == fn.lineno:
            return  # one-line function
        for arg, d in pairs:
            mutable = isinstance(d, (ast.List, ast.Dict, ast.Set)) or (
                isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id in ("list", "dict", "set")
                and not d.args)
            if not mutable:
                continue
            default_src = self.src.seg(d)
            line_text = self.src.lines[first.lineno - 1]
            indent = line_text[:len(line_text) - len(line_text.lstrip())]
            unit = "    " if not indent.startswith("\t") else "\t"
            guard = f"{indent}if {arg.arg} is None:\n{indent}{unit}{arg.arg} = {default_src}\n"
            ins = self.src.starts[first.lineno - 1]
            da, db = self.src.span(d)
            text = self.src.text[:da] + "None" + self.src.text[db:ins] + guard + self.src.text[ins:]
            c_before = f"{arg.arg}={default_src}"
            self.add(fn, "mutable_default", text, c_before, f"{arg.arg}=None + new {default_src} per call")

    def _string_keys(self, value_src: str) -> dict[str, int]:
        keys: dict[str, int] = {}
        for m in ast.walk(self.tree):
            k = None
            if isinstance(m, ast.Subscript) and isinstance(m.slice, ast.Constant) and isinstance(m.slice.value, str):
                if self.src.seg(m.value) == value_src:
                    k = m.slice.value
            elif isinstance(m, ast.Call) and isinstance(m.func, ast.Attribute) and m.func.attr == "get" and m.args \
                    and isinstance(m.args[0], ast.Constant) and isinstance(m.args[0].value, str):
                if self.src.seg(m.func.value) == value_src:
                    k = m.args[0].value
            if k is not None:
                keys[k] = keys.get(k, 0) + 1
        return keys

    def _key_alternatives(self, key_node: ast.Constant, value_src: str) -> None:
        old = key_node.value
        seg = self.src.seg(key_node)
        if len(seg) < 2 or seg[0] not in "'\"" or seg[1:-1] != old:
            return  # unusual literal (prefix, escapes, f-string position quirk): leave it alone
        q = seg[0]
        old_tokens = set(old.lower().split("_"))
        alts = [k for k in self._string_keys(value_src) if k != old and re.fullmatch(r"[A-Za-z_][\w\-]*", k)]
        alts.sort(key=lambda k: (-len(old_tokens & set(k.lower().split("_"))), -self._string_keys(value_src)[k], k))
        a, b = self.src.span(key_node)
        for i, k in enumerate(alts[:6]):
            self.add(key_node, "wrong_key", self.src.replace(a, b, f"{q}{k}{q}"),
                     f"{value_src}[{seg}]", f"{value_src}[{q}{k}{q}]", extra=i)

    def subscript_key(self, n: ast.Subscript) -> None:
        if isinstance(n.slice, ast.Constant) and isinstance(n.slice.value, str) and isinstance(n.ctx, ast.Load):
            self._key_alternatives(n.slice, self.src.seg(n.value))

    def get_key(self, n: ast.Call) -> None:
        if isinstance(n.func, ast.Attribute) and n.func.attr == "get" and n.args \
                and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
            self._key_alternatives(n.args[0], self.src.seg(n.func.value))

    def swap_args(self, n: ast.Call) -> None:
        if len(n.args) != 2 or n.keywords or any(isinstance(a, ast.Starred) for a in n.args):
            return
        x, y = n.args
        sx, sy = self.src.seg(x), self.src.seg(y)
        if sx == sy:
            return
        ax, bx = self.src.span(x)
        ay, by = self.src.span(y)
        text = self.src.text[:ax] + sy + self.src.text[bx:ay] + sx + self.src.text[by:]
        self.add(n, "swap_args", text, f"({sx}, {sy})", f"({sy}, {sx})")

    def remove_not(self, n: ast.UnaryOp) -> None:
        a, b = self.src.span(n)
        inner = _paren(self.src.seg(n.operand), n.operand) if isinstance(self._parents.get(n), (ast.BoolOp, ast.BinOp)) \
            else self.src.seg(n.operand)
        self.add(n, "negation", self.src.replace(a, b, inner), self.src.seg(n), inner)

    def add_not(self, n: ast.AST) -> None:
        t = n.test
        a, b = self.src.span(t)
        s = self.src.seg(t)
        new = f"not {_paren(s, t)}"
        self.add(t, "negation", self.src.replace(a, b, new), s, new)

    def wrong_variable(self, n: ast.Name) -> None:
        parent = self._parents.get(n)
        if isinstance(parent, ast.Call) and parent.func is n:
            return
        if n.id in BUILTIN_NAMES or n.id in ("self", "cls"):
            return
        fn = self.func_of(n)
        if fn is None:
            return
        names = [a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs]
        for m in ast.walk(fn):
            if isinstance(m, ast.Name) and isinstance(m.ctx, ast.Store) and m.id not in names:
                names.append(m.id)
        alts = [x for x in names if x != n.id and x not in ("self", "cls")][:4]
        a, b = self.src.span(n)
        for i, x in enumerate(alts):
            self.add(n, "wrong_variable", self.src.replace(a, b, x), n.id, x, extra=i)

    def return_value(self, n: ast.Return) -> None:
        fn = self.func_of(n)
        if fn is None:
            return
        cur = self.src.seg(n.value) if n.value is not None else "None"
        options: list[str] = []
        for m in ast.walk(fn):
            if isinstance(m, ast.Return) and m is not n and m.value is not None:
                options.append(self.src.seg(m.value))
        for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs:
            options.append(a.arg)
        for m in ast.walk(fn):
            if isinstance(m, ast.Name) and isinstance(m.ctx, ast.Store):
                options.append(m.id)
        seen = set()
        options = [o for o in options if o not in ("self", "cls", cur) and "\n" not in o
                   and not (o in seen or seen.add(o))][:6]
        a, b = self.src.span(n)
        for i, o in enumerate(options):
            new = f"return {o}"
            self.add(n, "return_value", self.src.replace(a, b, new), self.src.seg(n), new, extra=i)

    def none_checks(self) -> None:
        """Insert `if x is None:` before the first suspicious statement that subscripts / dereferences x."""
        http = any(isinstance(n, ast.ImportFrom) and any(a.name == "HTTPException" for a in n.names)
                   for n in ast.walk(self.tree))
        done: set[tuple[int, str]] = set()
        for stmt in [s for s in ast.walk(self.tree) if isinstance(s, ast.stmt) and s.lineno in self.scores]:
            if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.If, ast.For, ast.While,
                                 ast.With, ast.Try)):
                continue
            fn = self.func_of(stmt)
            if fn is None:
                continue
            assigned_from_call = {t.id for a in ast.walk(fn) if isinstance(a, ast.Assign) and isinstance(a.value, ast.Call)
                                  for t in a.targets if isinstance(t, ast.Name)}
            for m in ast.walk(stmt):
                v = m.value if isinstance(m, (ast.Subscript, ast.Attribute)) else None
                if not isinstance(v, ast.Name) or v.id not in assigned_from_call or (fn.lineno, v.id) in done:
                    continue
                checked = any(isinstance(c, ast.Compare) and isinstance(c.left, ast.Name) and c.left.id == v.id
                              and any(isinstance(o, (ast.Is, ast.IsNot)) for o in c.ops) for c in ast.walk(fn))
                if checked:
                    continue
                done.add((fn.lineno, v.id))
                line_text = self.src.lines[stmt.lineno - 1]
                indent = line_text[:len(line_text) - len(line_text.lstrip())]
                unit = "    "
                action = 'raise HTTPException(status_code=404, detail="Not found")' if http else "return None"
                guard = f"{indent}if {v.id} is None:\n{indent}{unit}{action}\n"
                at = self.src.starts[stmt.lineno - 1]
                self.add(stmt, "none_check", self.src.text[:at] + guard + self.src.text[at:], "(no check)",
                         f"if {v.id} is None: {action}")

    def missing_statements(self) -> None:
        """Insert a statement that exists elsewhere in the same code next to a top suspicious line."""
        stmts: list[ast.stmt] = [s for s in ast.walk(self.tree) if isinstance(s, ast.stmt)]
        donors_all = []
        for s in stmts:
            if s.lineno != s.end_lineno:
                continue
            if isinstance(s, ast.AugAssign) or (isinstance(s, ast.Expr) and isinstance(s.value, ast.Call)) or \
                    (isinstance(s, ast.Assign) and len(s.targets) == 1):
                donors_all.append(s)
        targets = sorted((s for s in stmts if s.lineno in self.scores and s.lineno == s.end_lineno
                          and self.func_of(s) is not None
                          and not isinstance(s, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))),
                         key=lambda s: -self.scores.get(s.lineno, 0))[:6]
        for t in targets:
            fn = self.func_of(t)
            same_fn = [d for d in donors_all if self.func_of(d) is fn]
            others = [d for d in donors_all if self.func_of(d) is not fn]
            seen: set[str] = set()
            line_text = self.src.lines[t.lineno - 1]
            indent = line_text[:len(line_text) - len(line_text.lstrip())]
            neighbours = {self.src.lines[k].strip() for k in range(max(0, t.lineno - 2), min(len(self.src.lines), t.lineno + 1))}
            count = 0
            for d in same_fn + others:
                code = self.src.seg(d).strip()
                if code in seen or code in neighbours:
                    continue
                seen.add(code)
                count += 1
                if count > 8:
                    break
                at = self.src.starts[t.lineno - 1]
                new = self.src.text[:at] + indent + code + "\n" + self.src.text[at:]
                self.add(t, "missing_statement", new, "(nothing)", code, extra=count)
                if not isinstance(t, (ast.Return, ast.Raise, ast.Continue, ast.Break)):
                    after = self.src.starts[t.lineno]
                    new2 = self.src.text[:after] + indent + code + "\n" + self.src.text[after:]
                    self.add(t, "missing_statement", new2, "(nothing)", code, extra=count + 1)

    def _preview(self, node: ast.AST, new_text: str) -> str:
        """The changed fragment of `node` in the new text (for display)."""
        a, b = self.src.span(node)
        delta = len(new_text) - len(self.src.text)
        return new_text[a:b + delta]


def _ensure_import_copy(text: str) -> str | None:
    """Make sure `copy` refers to the standard module; add `import copy` after the module's imports."""
    try:
        tree = ast.parse(text)
    except SyntaxError:
        return None
    for node in tree.body:
        if isinstance(node, ast.Import) and any(a.name == "copy" and a.asname in (None, "copy") for a in node.names):
            return text
        if isinstance(node, ast.ImportFrom) and any((a.asname or a.name) == "copy" for a in node.names):
            return None  # `copy` already means something else here
        if isinstance(node, (ast.Assign, ast.FunctionDef, ast.ClassDef)):
            names = [t.id for t in getattr(node, "targets", []) if isinstance(t, ast.Name)] + [getattr(node, "name", "")]
            if "copy" in names:
                return None
    lines = text.splitlines(keepends=True)
    imports = [n for n in tree.body if isinstance(n, (ast.Import, ast.ImportFrom))
               and not (isinstance(n, ast.ImportFrom) and n.module == "__future__")]
    if imports:
        # standard-library imports come first (PEP 8 / isort), so `import copy` goes before the first import
        at = imports[0].lineno - 1
        return "".join(lines[:at]) + "import copy\n" + "".join(lines[at:])
    after = 0
    for node in tree.body:
        is_doc = isinstance(node, ast.Expr) and isinstance(node.value, ast.Constant) and isinstance(node.value.value, str)
        if (is_doc and node is tree.body[0]) or (isinstance(node, ast.ImportFrom) and node.module == "__future__"):
            after = node.end_lineno
        else:
            break
    if after:
        return "".join(lines[:after]) + "\nimport copy\n" + "".join(lines[after:])
    return "import copy\n" + text


def candidates_for_file(rel: str, text: str, line_scores: dict[int, float]) -> list[Candidate]:
    """All single-change candidates on the scored lines of one file."""
    try:
        return _Maker(rel, text, line_scores).run()
    except (SyntaxError, ValueError, RecursionError):
        return []
