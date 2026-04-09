---
name: math-compute
description: 'Compute mathematical expressions and formulas. Use when the user asks to calculate, evaluate, or solve a math expression like cos(60)*sin(35), sqrt(144), log(1000), 2^10, or any arithmetic/trigonometric/logarithmic formula. Triggers on: calculate, compute, evaluate, solve, math, formula, expression, trig, sin, cos, tan, sqrt, log, ln, factorial.'
argument-hint: 'A math expression, e.g. cos(60)*sin(35)'
---

# Mathematical Formula Computer

## When to Use
- User asks to calculate or evaluate a math expression
- Expressions involving trig functions (sin, cos, tan), logarithms, square roots, powers, factorials
- Unit conversions between degrees and radians
- Any arithmetic formula that needs a precise numerical answer

## Procedure

1. Parse the user's expression
2. Run [compute.py](./scripts/compute.py) with the expression as argument
3. Return the result with the expression and intermediate steps shown

## Supported Functions

| Function | Syntax | Example |
|----------|--------|---------|
| Trig (degrees) | `sin(60)`, `cos(45)`, `tan(30)` | `sin(30)` → 0.5 |
| Trig (radians) | `sin(rad(pi/4))` | `sin(rad(0.7854))` → 0.7071 |
| Inverse trig | `asin(0.5)`, `acos(0.5)`, `atan(1)` | Returns degrees |
| Square root | `sqrt(144)` | 12.0 |
| Power | `2^10` or `pow(2,10)` | 1024 |
| Logarithms | `log(1000)` (base-10), `ln(100)` (natural) | `log(1000)` → 3.0 |
| Log base N | `log2(256)`, `logb(8,2)` | `log2(256)` → 8.0 |
| Factorial | `fact(5)` or `5!` | 120 |
| Abs value | `abs(-42)` | 42 |
| Constants | `pi`, `e`, `tau` | 3.14159..., 2.71828... |
| Combinatorics | `comb(10,3)`, `perm(5,2)` | 120, 20 |
| Hyperbolic | `sinh(1)`, `cosh(1)`, `tanh(1)` | |
| Ceiling/Floor | `ceil(3.2)`, `floor(3.8)` | 4, 3 |

## Running the Script

```bash
python .github/skills/math-compute/scripts/compute.py "cos(60)*sin(35)"
```

Output:
```
Expression: cos(60) * sin(35)
Result:     0.28678825834770614
```

## Notes
- Trig functions default to **degrees** (not radians) for convenience
- Use `rad()` to wrap values that are already in radians
- Use `deg()` to convert radians to degrees
- Operator precedence follows standard math rules
- The script is safe — it only allows math operations (no eval of arbitrary code)
