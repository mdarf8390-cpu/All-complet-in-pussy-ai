"""Calculator plugin: safe arithmetic, Bengali or English.

    হিসাব করো ২+৩        -> উত্তর: ৫
    ১০ গুণ ৪              -> ৪০
    calculate (2+3)*4     -> 20

Evaluation walks a whitelisted AST (numbers, + - * / // % **,
parentheses, unary +/-, sqrt/abs/round/min/max, pi/e) — ``eval`` is
never used, so a hostile expression cannot run code.
"""

from __future__ import annotations

import ast
import math
import re
from typing import Optional, Union

from utils.helpers import to_bengali_digits, to_english_digits

_OPERATORS = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
    ast.Pow: lambda a, b: a ** b,
}
_FUNCTIONS = {"sqrt": math.sqrt, "abs": abs, "round": round,
              "min": min, "max": max}
_CONSTANTS = {"pi": math.pi, "e": math.e}

# Bengali operator words -> symbols (longest first so ভাগফল etc. is safe).
_WORD_OPERATORS = [
    ("যোগ", "+"), ("বিয়োগ", "-"), ("বিয়োগ", "-"),
    ("গুণ", "*"), ("ভাগ", "/"),
]
_PREFIXES = ("হিসাব করো", "হিসাব কর", "হিসাব", "calculate", "calc",
             "কত হয়", "কত হবে")


def _eval_node(node: ast.AST) -> float:
    if isinstance(node, ast.Expression):
        return _eval_node(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id in _CONSTANTS:
        return _CONSTANTS[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _eval_node(node.operand)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        left, right = _eval_node(node.left), _eval_node(node.right)
        if isinstance(node.op, ast.Pow) and abs(right) > 1000:
            raise ValueError("ঘাত অনেক বড়")
        return _OPERATORS[type(node.op)](left, right)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id in _FUNCTIONS and not node.keywords):
        return float(_FUNCTIONS[node.func.id](
            *[_eval_node(arg) for arg in node.args]))
    raise ValueError(f"অসমর্থিত হিসাব: {ast.dump(node)[:60]}")


def evaluate(expression: str) -> Union[int, float]:
    """Evaluate an arithmetic expression safely. Raises ValueError /
    ZeroDivisionError on bad input."""
    expr = to_english_digits(str(expression)).strip()
    expr = expr.replace("×", "*").replace("÷", "/").replace("^", "**")
    expr = expr.replace(",", "")
    if not expr:
        raise ValueError("খালি হিসাব")
    result = _eval_node(ast.parse(expr, mode="eval"))
    return int(result) if float(result).is_integer() else result


def parse_command(text: str) -> Optional[str]:
    """Extract the expression from a Bengali/English command, or None
    if *text* is not a calculation request."""
    cleaned = str(text or "").strip().rstrip("?।= ")
    lowered = cleaned.lower()
    had_prefix = False
    for prefix in _PREFIXES:
        if lowered.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip(" :")
            lowered = cleaned.lower()
            had_prefix = True
            break
    for word, symbol in _WORD_OPERATORS:
        cleaned = cleaned.replace(word, f" {symbol} ")
    # A bare expression counts only if it contains a digit and an operator.
    has_digit = any(ch.isdigit() for ch in to_english_digits(cleaned))
    has_operator = any(op in cleaned for op in "+-*/%()")
    if has_digit and (had_prefix or has_operator):
        # Keep only expression characters.
        expr = re.sub(r"[^0-9০-৯+\-*/%().×÷^a-zA-Z_ ]", "", cleaned).strip()
        return expr or None
    return None


def format_result(value: Union[int, float]) -> str:
    if isinstance(value, float):
        value = round(value, 10)
    return to_bengali_digits(value)


class CalculatorPlugin:
    name = "calculator"
    description_bn = "হিসাব-নিকাশ (যেমন: হিসাব করো ২+৩)"

    def can_handle(self, text: str) -> bool:
        return parse_command(text) is not None

    def handle(self, text: str) -> str:
        expression = parse_command(text)
        if expression is None:
            return "কী হিসাব করব বুঝতে পারিনি। যেমন বলো: হিসাব করো ২+৩"
        try:
            result = evaluate(expression)
        except ZeroDivisionError:
            return "শূন্য দিয়ে ভাগ করা যায় না।"
        except Exception:
            return f"দুঃখিত, '{expression}' হিসাবটা করতে পারলাম না।"
        shown = to_bengali_digits(
            to_english_digits(expression).replace("*", "×").replace("/", "÷"))
        return f"{shown} = {format_result(result)}"


calculator_plugin = CalculatorPlugin()

__all__ = ["CalculatorPlugin", "calculator_plugin", "evaluate",
           "parse_command", "format_result"]
