"""只允許純數學運算式的安全求值（用來獨立驗算模型給的答案，絕不 eval 任意程式）。"""
from __future__ import annotations

import ast
import cmath
import math
import operator

_FUNCS = {
    n: getattr(math, n)
    for n in ("sqrt", "sin", "cos", "tan", "asin", "acos", "atan", "atan2", "sinh", "cosh", "tanh",
              "log", "log10", "log2", "exp", "radians", "degrees", "hypot", "fabs", "floor", "ceil")
}
_FUNCS.update({"abs": abs, "min": min, "max": max, "round": round, "phase": cmath.phase})
_CONSTS = {"pi": math.pi, "e": math.e}
_BIN = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.Pow: operator.pow, ast.Mod: operator.mod,
    ast.FloorDiv: operator.floordiv,
}
_UN = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_MAX_LEN = 500


def safe_eval(expr: str):
    if len(expr) > _MAX_LEN:
        raise ValueError("運算式過長")
    return _ev(ast.parse(expr.strip(), mode="eval").body)


def _ev(n: ast.AST):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float, complex)) and not isinstance(n.value, bool):
        return n.value
    if isinstance(n, ast.Name) and n.id in _CONSTS:
        return _CONSTS[n.id]
    if isinstance(n, ast.BinOp) and type(n.op) in _BIN:
        a, b = _ev(n.left), _ev(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 1000:
            raise ValueError("指數過大")
        return _BIN[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
        return _UN[type(n.op)](_ev(n.operand))
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
        return _FUNCS[n.func.id](*[_ev(a) for a in n.args])
    raise ValueError(f"不允許的運算式節點：{type(n).__name__}")
