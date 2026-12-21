"""Safe arithmetic evaluation for the search bar (calculator results).

Only numbers and the operators + - * / // % ** (plus parentheses) are
allowed. The expression is parsed with `ast` and every node is checked -
user input is never passed to eval().
"""

import ast
import operator

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}

_MAX_LENGTH = 100
_MAX_EXPONENT = 512
_ALLOWED_CHARS = set("0123456789+-*/%^()., ")


def evaluate(text: str) -> str | None:
    """Return the formatted result of an arithmetic expression, or None."""
    expression = text.strip().replace("^", "**").replace("×", "*").replace("÷", "/")
    if not expression or len(expression) > _MAX_LENGTH:
        return None
    if not any(char.isdigit() for char in expression):
        return None
    if not all(char in _ALLOWED_CHARS or char.isdigit() for char in expression):
        return None
    try:
        tree = ast.parse(expression, mode="eval")
        value = _eval_node(tree.body)
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    return _format(value)


def _eval_node(node: ast.AST) -> int | float:
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return node.value
    if isinstance(node, ast.BinOp) and type(node.op) in _BIN_OPS:
        left = _eval_node(node.left)
        right = _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > _MAX_EXPONENT:
            raise ValueError("exponent too large")
        return _BIN_OPS[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and type(node.op) in _UNARY_OPS:
        return _UNARY_OPS[type(node.op)](_eval_node(node.operand))
    raise ValueError("not an arithmetic expression")


def _format(value: int | float) -> str:
    if isinstance(value, float):
        if value.is_integer() and abs(value) < 1e15:
            return str(int(value))
        return f"{value:.10g}"
    return str(value)
