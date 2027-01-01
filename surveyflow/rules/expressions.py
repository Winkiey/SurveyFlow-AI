"""Declarative expression evaluation without eval().

Whitelisted AST: literals, names (from context), comparisons, boolean ops,
``in``/``not in``, arithmetic, unary not/minus. No calls, attributes,
subscripts or comprehensions — questionnaire text can never execute code.
"""
from __future__ import annotations

import ast
import operator
from typing import Any

_BIN = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
        ast.Div: operator.truediv, ast.Mod: operator.mod}
_CMP = {ast.Eq: operator.eq, ast.NotEq: operator.ne, ast.Lt: operator.lt,
        ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge,
        ast.In: lambda a, b: a in b, ast.NotIn: lambda a, b: a not in b}


class ExpressionError(ValueError):
    pass


def evaluate(expression: str, context: dict[str, Any]) -> Any:
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as e:
        raise ExpressionError(f"invalid expression: {e}") from e
    return _eval(tree.body, context)


def _eval(node: ast.AST, ctx: dict[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (str, int, float, bool)) or node.value is None:
            return node.value
        raise ExpressionError("literal type not allowed")
    if isinstance(node, ast.Name):
        if node.id in ctx:
            return ctx[node.id]
        if node.id in ("true", "True"):
            return True
        if node.id in ("false", "False"):
            return False
        return None  # unanswered question -> None, comparisons simply fail
    if isinstance(node, ast.BoolOp):
        vals = [_eval(v, ctx) for v in node.values]
        return all(vals) if isinstance(node.op, ast.And) else any(vals)
    if isinstance(node, ast.UnaryOp):
        v = _eval(node.operand, ctx)
        if isinstance(node.op, ast.Not):
            return not v
        if isinstance(node.op, ast.USub) and isinstance(v, (int, float)):
            return -v
        raise ExpressionError("unary operator not allowed")
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN:
        left, right = _eval(node.left, ctx), _eval(node.right, ctx)
        if not all(isinstance(x, (int, float)) and not isinstance(x, bool)
                   for x in (left, right)):
            raise ExpressionError("arithmetic requires numbers")
        return _BIN[type(node.op)](left, right)
    if isinstance(node, ast.Compare):
        left = _eval(node.left, ctx)
        for op, comp in zip(node.ops, node.comparators, strict=False):
            if type(op) not in _CMP:
                raise ExpressionError("comparison not allowed")
            right = _eval(comp, ctx)
            try:
                ok = _CMP[type(op)](left, right)
            except TypeError:
                ok = False
            if not ok:
                return False
            left = right
        return True
    if isinstance(node, (ast.List, ast.Tuple)):
        return [_eval(e, ctx) for e in node.elts]
    raise ExpressionError(f"syntax not allowed: {type(node).__name__}")


def condition_matches(condition: Any, answers: dict[str, Any]) -> bool:
    """Evaluate a visibility condition in any supported shape."""
    if condition is None:
        return True
    if isinstance(condition, bool):
        return condition
    if isinstance(condition, str):
        return bool(evaluate(condition, answers))
    if isinstance(condition, list):
        return all(condition_matches(c, answers) for c in condition)
    if isinstance(condition, dict):
        if "all" in condition:
            return all(condition_matches(c, answers) for c in condition["all"])
        if "any" in condition:
            return any(condition_matches(c, answers) for c in condition["any"])
        if "expression" in condition:
            return bool(evaluate(str(condition["expression"]), answers))
        qid = condition.get("question_id") or condition.get("source_question_id")
        if qid is None:
            return True
        actual = answers.get(qid)
        op = condition.get("operator", "eq")
        expected = condition.get("value")
        ops = {
            "eq": lambda: actual == expected, "ne": lambda: actual != expected,
            "gt": lambda: actual is not None and actual > expected,
            "gte": lambda: actual is not None and actual >= expected,
            "lt": lambda: actual is not None and actual < expected,
            "lte": lambda: actual is not None and actual <= expected,
            "in": lambda: actual in (expected or []),
            "contains": lambda: expected in actual if isinstance(actual, (list, str)) else False,
            "answered": lambda: actual not in (None, "", []),
            "not_answered": lambda: actual in (None, "", []),
        }
        fn = ops.get(op)
        if fn is None:
            raise ExpressionError(f"unknown operator: {op}")
        try:
            return bool(fn())
        except TypeError:
            return False
    return True
