"""
Controlled Calculation Server (Day 3 Hardened).

Replaces arbitrary exec() with an AST-whitelisted calculate(expression) tool
that enforces strict syntax, length, AST depth/node count, and numeric limits.
"""

from __future__ import annotations

import ast
import math
import operator
from typing import Any

from mcp.server.mcpserver import MCPServer

mcp_server = MCPServer("python-server")

MAX_EXPRESSION_LENGTH = 300
MAX_AST_NODES = 80
MAX_AST_DEPTH = 16
MAX_ABS_VALUE = 1e12
MAX_EXPONENT = 50

BINARY_OPS: dict[type[ast.operator], Any] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

UNARY_OPS: dict[type[ast.unaryop], Any] = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

SAFE_FUNCTIONS: dict[str, Any] = {
    "abs": abs,
    "round": round,
    "min": min,
    "max": max,
    "pow": pow,
}


class SafeCalcError(ValueError):
    """Raised when an expression violates AST or numeric safety limits."""


def _check_limits(node: ast.AST, depth: int = 1, counter: list[int] | None = None) -> int:
    if counter is None:
        counter = [0]
    counter[0] += 1
    if counter[0] > MAX_AST_NODES:
        raise SafeCalcError(f"Expression exceeds maximum AST node count ({MAX_AST_NODES})")
    if depth > MAX_AST_DEPTH:
        raise SafeCalcError(f"Expression exceeds maximum AST depth ({MAX_AST_DEPTH})")

    for child in ast.iter_child_nodes(node):
        _check_limits(child, depth + 1, counter)
    return counter[0]


def _check_number(val: int | float) -> int | float:
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise SafeCalcError(f"Unsupported value type: {type(val).__name__}")
    if math.isnan(val) or math.isinf(val):
        raise SafeCalcError("Numeric overflow or NaN result is not allowed")
    if abs(val) > MAX_ABS_VALUE:
        raise SafeCalcError(f"Numeric value {val} exceeds allowed magnitude ({MAX_ABS_VALUE:g})")
    return val


def _eval_ast(node: ast.AST) -> int | float:
    if isinstance(node, ast.Expression):
        return _eval_ast(node.body)

    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise SafeCalcError(f"Only numeric constants are allowed, got {type(node.value).__name__}")
        return _check_number(node.value)

    if isinstance(node, ast.UnaryOp):
        op_type = type(node.op)
        if op_type not in UNARY_OPS:
            raise SafeCalcError(f"Disallowed unary operator: {op_type.__name__}")
        operand = _eval_ast(node.operand)
        return _check_number(UNARY_OPS[op_type](operand))

    if isinstance(node, ast.BinOp):
        op_type = type(node.op)
        if op_type not in BINARY_OPS:
            raise SafeCalcError(f"Disallowed binary operator: {op_type.__name__}")
        left = _eval_ast(node.left)
        right = _eval_ast(node.right)
        if op_type is ast.Pow and abs(right) > MAX_EXPONENT:
            raise SafeCalcError(f"Exponent {right} exceeds limit ({MAX_EXPONENT})")
        if op_type in (ast.Div, ast.FloorDiv, ast.Mod) and right == 0:
            raise SafeCalcError("Division by zero is not allowed")
        return _check_number(BINARY_OPS[op_type](left, right))

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name) or node.keywords:
            raise SafeCalcError("Only simple calls to whitelisted math functions are allowed")
        fn_name = node.func.id
        if fn_name not in SAFE_FUNCTIONS:
            raise SafeCalcError(f"Function '{fn_name}' is not in the calculation whitelist")
        if not node.args:
            raise SafeCalcError(f"Function '{fn_name}' requires at least one argument")
        args = [_eval_ast(arg) for arg in node.args]
        if fn_name == "pow" and len(args) >= 2 and abs(args[1]) > MAX_EXPONENT:
            raise SafeCalcError(f"Exponent {args[1]} exceeds limit ({MAX_EXPONENT})")
        if fn_name == "round" and len(args) == 2 and not isinstance(args[1], int):
            raise SafeCalcError("round() second argument must be an integer")
        result = SAFE_FUNCTIONS[fn_name](*args)
        return _check_number(result)

    raise SafeCalcError(f"Disallowed syntax element: {type(node).__name__}")


def evaluate_expression(expression: str) -> int | float:
    if not isinstance(expression, str) or not expression.strip():
        raise SafeCalcError("Expression must be a non-empty string")
    expr = expression.strip()
    if len(expr) > MAX_EXPRESSION_LENGTH:
        raise SafeCalcError(f"Expression length ({len(expr)}) exceeds limit ({MAX_EXPRESSION_LENGTH})")

    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError as e:
        raise SafeCalcError(f"Invalid expression syntax: {e.msg}") from e

    _check_limits(tree)
    return _eval_ast(tree)


@mcp_server.tool()
def calculate(expression: str) -> str:
    """受控数学计算工具：通过 AST 白名单计算错误率、百分比、差值、可用率、比例与 round/min/max/abs。Evaluates safe mathematical expressions."""
    try:
        value = evaluate_expression(expression)
        if isinstance(value, float):
            formatted = f"{value:.10g}"
        else:
            formatted = str(value)
        return formatted
    except SafeCalcError as e:
        return f"Error: Blocked calculation - {e}"
    except Exception as e:
        return f"Error: Calculation failed - {type(e).__name__}: {str(e)}"


if __name__ == "__main__":
    mcp_server.run(transport="stdio")
