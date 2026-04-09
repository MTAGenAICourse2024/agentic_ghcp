#!/usr/bin/env python3
"""
Mathematical Formula Computer
Safely evaluates math expressions with trig (degrees), logs, roots, factorials.

Usage:
    python compute.py "cos(60)*sin(35)"
    python compute.py "sqrt(144) + 2^10"
    python compute.py "log(1000) + ln(e^3)"
"""

import ast
import math
import operator
import sys


# ── Allowed functions (whitelist — nothing else can execute) ──────────

FUNCTIONS = {
    # Trig (input in degrees)
    "sin":   lambda x: math.sin(math.radians(x)),
    "cos":   lambda x: math.cos(math.radians(x)),
    "tan":   lambda x: math.tan(math.radians(x)),
    # Inverse trig (returns degrees)
    "asin":  lambda x: math.degrees(math.asin(x)),
    "acos":  lambda x: math.degrees(math.acos(x)),
    "atan":  lambda x: math.degrees(math.atan(x)),
    "atan2": lambda y, x: math.degrees(math.atan2(y, x)),
    # Hyperbolic
    "sinh":  math.sinh,
    "cosh":  math.cosh,
    "tanh":  math.tanh,
    "asinh": math.asinh,
    "acosh": math.acosh,
    "atanh": math.atanh,
    # Radians/degrees conversion helpers
    "rad":   lambda x: x,            # identity — marks value as already radians
    "deg":   math.degrees,
    "radians": math.radians,
    "degrees": math.degrees,
    # Roots & powers
    "sqrt":  math.sqrt,
    "cbrt":  lambda x: x ** (1/3) if x >= 0 else -((-x) ** (1/3)),
    "pow":   pow,
    "exp":   math.exp,
    # Logarithms
    "log":   math.log10,             # log = base-10
    "log10": math.log10,
    "log2":  math.log2,
    "ln":    math.log,               # ln = natural log
    "logb":  lambda x, b: math.log(x) / math.log(b),  # log base b
    # Factorial & combinatorics
    "fact":  math.factorial,
    "factorial": math.factorial,
    "comb":  math.comb,
    "perm":  math.perm,
    # Rounding & misc
    "abs":   abs,
    "ceil":  math.ceil,
    "floor": math.floor,
    "round": round,
    "gcd":   math.gcd,
    "lcm":   math.lcm,
    "max":   max,
    "min":   min,
    "mod":   operator.mod,
    "hypot": math.hypot,
}

CONSTANTS = {
    "pi":    math.pi,
    "e":     math.e,
    "tau":   math.tau,
    "inf":   math.inf,
    "phi":   (1 + math.sqrt(5)) / 2,
}

# Allowed AST node types for safe evaluation
ALLOWED_NODES = (
    ast.Expression, ast.Module,
    ast.Constant,                   # literals
    ast.UnaryOp, ast.UAdd, ast.USub,
    ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div,
    ast.FloorDiv, ast.Mod, ast.Pow,
    ast.Call, ast.Name, ast.Load,
    ast.Tuple, ast.List,            # for multi-arg functions
)


def _preprocess(expr: str) -> str:
    """Normalize expression syntax before parsing."""
    # Replace ^ with ** for exponentiation
    # Simple approach: only replace ^ that isn't inside a string
    result = []
    i = 0
    while i < len(expr):
        if expr[i] == '^':
            result.append('**')
        elif expr[i] == '!' and (i + 1 >= len(expr) or not expr[i + 1].isalpha()):
            # Trailing ! → wrap preceding number/parens in fact()
            # Find the start of the number or closing paren
            j = len(result) - 1
            if j >= 0 and result[j] == ')':
                # Find matching open paren
                depth = 1
                j -= 1
                while j >= 0 and depth > 0:
                    if result[j] == ')':
                        depth += 1
                    elif result[j] == '(':
                        depth -= 1
                    j -= 1
                j += 1
                inner = ''.join(result[j:])
                result = result[:j]
                result.append(f'fact{inner}')
            elif j >= 0:
                # Find start of number
                while j > 0 and (result[j-1].isdigit() or result[j-1] == '.'):
                    j -= 1
                num = ''.join(result[j:])
                result = result[:j]
                result.append(f'fact({num})')
            else:
                result.append('!')
        else:
            result.append(expr[i])
        i += 1
    return ''.join(result)


def _safe_eval_node(node):
    """Recursively evaluate an AST node (safe — whitelist only)."""
    if isinstance(node, ast.Expression):
        return _safe_eval_node(node.body)

    if isinstance(node, ast.Constant):
        val = node.value
        if isinstance(val, (int, float, complex)):
            return val
        raise ValueError(f"Non-numeric constant: {val!r}")

    if isinstance(node, ast.Name):
        name = node.id.lower()
        if name in CONSTANTS:
            return CONSTANTS[name]
        raise ValueError(f"Unknown name: '{node.id}' — available constants: {', '.join(CONSTANTS)}")

    if isinstance(node, ast.UnaryOp):
        operand = _safe_eval_node(node.operand)
        if isinstance(node.op, ast.UAdd):
            return +operand
        if isinstance(node.op, ast.USub):
            return -operand
        raise ValueError(f"Unsupported unary op: {type(node.op).__name__}")

    if isinstance(node, ast.BinOp):
        left = _safe_eval_node(node.left)
        right = _safe_eval_node(node.right)
        ops = {
            ast.Add: operator.add,
            ast.Sub: operator.sub,
            ast.Mult: operator.mul,
            ast.Div: operator.truediv,
            ast.FloorDiv: operator.floordiv,
            ast.Mod: operator.mod,
            ast.Pow: operator.pow,
        }
        op_fn = ops.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        return op_fn(left, right)

    if isinstance(node, ast.Call):
        if not isinstance(node.func, ast.Name):
            raise ValueError("Only direct function calls allowed (no methods or chaining)")
        fname = node.func.id.lower()
        if fname not in FUNCTIONS:
            raise ValueError(f"Unknown function: '{node.func.id}' — available: {', '.join(sorted(FUNCTIONS))}")
        args = [_safe_eval_node(a) for a in node.args]
        return FUNCTIONS[fname](*args)

    if isinstance(node, (ast.Tuple, ast.List)):
        return [_safe_eval_node(e) for e in node.elts]

    raise ValueError(f"Disallowed expression element: {type(node).__name__}")


def _validate_ast(node):
    """Ensure only whitelisted node types are in the AST."""
    if not isinstance(node, ALLOWED_NODES):
        raise ValueError(
            f"Unsafe expression element: {type(node).__name__}. "
            "Only arithmetic, function calls, and constants are allowed."
        )
    for child in ast.iter_child_nodes(node):
        _validate_ast(child)


def compute(expr: str) -> float:
    """
    Safely compute a mathematical expression.
    Returns the numerical result.
    """
    processed = _preprocess(expr.strip())
    tree = ast.parse(processed, mode='eval')
    _validate_ast(tree)
    return _safe_eval_node(tree)


def main():
    if len(sys.argv) < 2:
        print("Usage: python compute.py \"<expression>\"")
        print("Examples:")
        print("  python compute.py \"cos(60)*sin(35)\"")
        print("  python compute.py \"sqrt(144) + 2^10\"")
        print("  python compute.py \"log(1000) + ln(e^3)\"")
        print("  python compute.py \"5! + comb(10,3)\"")
        sys.exit(1)

    expr = ' '.join(sys.argv[1:])
    try:
        result = compute(expr)
        print(f"Expression: {expr}")
        print(f"Result:     {result}")
    except (ValueError, SyntaxError, TypeError, ZeroDivisionError) as e:
        print(f"Expression: {expr}")
        print(f"Error:      {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
