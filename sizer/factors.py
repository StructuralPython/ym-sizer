"""
Custom strength modification factors: manufacturer or situation-specific factors stored
as data, with their formulas as strings.

A factor is stored in a data file (e.g. a grade's `factors` list in
sizer/data/*/*_specified_strengths.yml) as:

    name: K_Zb                 # the factor's symbol
    strength: f_b              # the specified strength it modifies
    mode: replace              # replace: used instead of the CSA O86 factor of the same name
                               # multiply: multiplies the strength, as K_D, K_H, K_S, K_T do
    description: Depth factor for edgewise bending
    cases:                     # the first case whose 'when' holds is used
    - when: d < d_small        # null (or omitted) = always
      formula: small_depth_factor
    - when: null
      formula: (d_ref / d) ** exponent
    constants:                 # in N, mm and MPa
    - {name: d_ref, value: 304.8, published: 12 in.}
    - {name: exponent, value: 0.125, published: 1/8}
    - {name: d_small, value: 88.9, published: 3-1/2 in.}
    - {name: small_depth_factor, value: 1.17, published: '1.17'}
    source: Roseburg Residential Design Guide (2022-04-26), p. 36, footnote 4
    note: null

'constants' may also be written as a mapping of name to value, e.g. {d_ref: 304.8}.

Formulas and conditions may use the constants and the member VARIABLES below. Only
numbers, names, arithmetic (+ - * / **), comparisons, `and`, `or`, `not`, and the
functions in FUNCTIONS are allowed: formulas are never passed to eval().
"""

import ast
import math
import operator
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Optional

MODES = ("replace", "multiply")

VARIABLES = {
    "b": "member width, mm",
    "d": "member depth (in the plane of bending), mm",
    "t": "member thickness, mm (= b)",
    "L": "overall member length, mm",
    "L_u": "laterally unsupported length for bending, mm",
    "L_x": "unsupported length for buckling about the x-axis, mm",
    "L_y": "unsupported length for buckling about the y-axis, mm",
    "L_b": "bearing length, mm",
    "K_D": "load duration factor of the load combination",
    "K_H": "system factor",
    "K_S": "service condition factor",
    "K_T": "treatment factor",
}

FUNCTIONS = {"min": min, "max": max, "sqrt": math.sqrt, "log10": math.log10}

_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.Pow: operator.pow,
}
_UNARY = {ast.USub: operator.neg, ast.UAdd: operator.pos, ast.Not: operator.not_}
_COMPARE = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}


class FactorError(ValueError):
    """A custom factor that cannot be read or evaluated"""


def parse(expression: str, where: str = "expression") -> ast.Expression:
    """
    Returns the parsed 'expression' after checking that it only uses the allowed syntax.
    Raises FactorError naming what is not allowed.
    """
    if not isinstance(expression, str) or not expression.strip():
        raise FactorError(f"{where} must be a non-empty string, not {expression!r}")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as error:
        raise FactorError(f"{where} {expression!r} is not a valid formula: {error.msg}") from None
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in FUNCTIONS:
                raise FactorError(
                    f"{where} {expression!r} calls {ast.unparse(node.func)!r}; only "
                    f"{', '.join(FUNCTIONS)} are allowed"
                )
            if node.keywords:
                raise FactorError(f"{where} {expression!r} uses keyword arguments")
        elif isinstance(node, ast.Constant):
            if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
                raise FactorError(f"{where} {expression!r} contains {node.value!r}; only numbers are allowed")
        elif isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Compare)):
            ops = node.ops if isinstance(node, ast.Compare) else [node.op]
            allowed = _COMPARE if isinstance(node, ast.Compare) else (
                _BINARY if isinstance(node, ast.BinOp) else _UNARY
            )
            for op in ops:
                if type(op) not in allowed:
                    raise FactorError(
                        f"{where} {expression!r} uses the operator {type(op).__name__}, "
                        "which is not allowed"
                    )
        elif not isinstance(
            node,
            (ast.Expression, ast.Name, ast.Load, ast.BoolOp, ast.And, ast.Or)
            + tuple(_BINARY) + tuple(_UNARY) + tuple(_COMPARE),
        ):
            raise FactorError(
                f"{where} {expression!r} uses {type(node).__name__}, which is not allowed"
            )
    return tree


def names_in(tree: ast.AST) -> set[str]:
    """
    Returns the variable names used in 'tree' (not the function names)
    """
    functions = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {
        n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in functions
    }


def evaluate(expression: str | ast.Expression, values: Mapping[str, Any]) -> float:
    """
    Returns the value of 'expression' with the names in 'values'. Raises FactorError for a
    name without a value, or syntax that is not allowed.
    """
    tree = parse(expression) if isinstance(expression, str) else expression
    text = ast.unparse(tree)

    def value_of(node):
        if isinstance(node, ast.Expression):
            return value_of(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            if node.id not in values:
                raise FactorError(f"{text!r} uses {node.id!r}, which has no value")
            if values[node.id] is None:
                raise FactorError(f"{text!r} uses {node.id!r}, which is None for this member")
            return values[node.id]
        if isinstance(node, ast.BinOp):
            return _BINARY[type(node.op)](value_of(node.left), value_of(node.right))
        if isinstance(node, ast.UnaryOp):
            return _UNARY[type(node.op)](value_of(node.operand))
        if isinstance(node, ast.BoolOp):
            results = (value_of(v) for v in node.values)
            return all(results) if isinstance(node.op, ast.And) else any(results)
        if isinstance(node, ast.Compare):
            left = value_of(node.left)
            for op, right_node in zip(node.ops, node.comparators):
                right = value_of(right_node)
                if not _COMPARE[type(op)](left, right):
                    return False
                left = right
            return True
        if isinstance(node, ast.Call):
            return FUNCTIONS[node.func.id](*(value_of(a) for a in node.args))
        raise FactorError(f"{text!r} uses {type(node).__name__}, which is not allowed")

    try:
        return value_of(tree)
    except (ArithmeticError, ValueError) as error:
        if isinstance(error, FactorError):
            raise
        raise FactorError(f"{text!r} could not be evaluated: {error}") from None


def substitute(tree: ast.Expression, values: Mapping[str, Any]) -> str:
    """
    Returns 'tree' as text with each name replaced by its value, e.g. '(304.8 / 355.6) ** 0.111'
    """

    class Substitute(ast.NodeTransformer):
        def visit_Name(self, node):
            value = values.get(node.id)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                shown = float(f"{value:.6g}")
                if shown.is_integer():
                    shown = int(shown)
                return ast.copy_location(ast.Constant(shown), node)
            return node

    copied = ast.parse(ast.unparse(tree), mode="eval")
    return ast.unparse(Substitute().visit(copied))


@dataclass(frozen=True)
class Case:
    """
    One case of a custom factor: 'formula' applies when 'when' holds (or always, if None)
    """

    formula: str
    when: Optional[str] = None


@dataclass(frozen=True)
class Constant:
    """
    A constant used in a custom factor's formulas: 'value' in N, mm, MPa and 'published',
    the value as the source states it
    """

    name: str
    value: float
    published: Optional[str] = None


@dataclass(frozen=True)
class Evaluation:
    """
    The result of evaluating a custom factor for a member
    """

    value: float
    formula: str
    substituted: str
    when: Optional[str]


@dataclass(frozen=True)
class CustomFactor:
    """
    A strength modification factor read from data. See the module docstring.
    """

    name: str
    strength: str
    mode: str
    cases: tuple[Case, ...]
    constants: tuple[Constant, ...] = ()
    description: Optional[str] = None
    source: Optional[str] = None
    note: Optional[str] = None

    def __post_init__(self):
        where = f"Factor {self.name!r}"
        if not isinstance(self.name, str) or not self.name.isidentifier():
            raise FactorError(f"{where}: the name must be a symbol such as K_Zb")
        if not isinstance(self.strength, str) or not self.strength:
            raise FactorError(f"{where}: 'strength' is required (e.g. f_b)")
        if self.mode not in MODES:
            raise FactorError(f"{where}: mode must be one of {MODES}, not {self.mode!r}")
        if not self.cases:
            raise FactorError(f"{where}: at least one case is required")
        constants = self.constant_values()
        if len(constants) != len(self.constants):
            raise FactorError(f"{where}: a constant is listed more than once")
        clash = set(constants) & (set(VARIABLES) | set(FUNCTIONS))
        if clash:
            raise FactorError(f"{where}: constants {sorted(clash)} have reserved names")
        known = set(constants) | set(VARIABLES)
        for i, case in enumerate(self.cases):
            last = i == len(self.cases) - 1
            for part, text in (("when", case.when), ("formula", case.formula)):
                if part == "when" and text is None:
                    if not last:
                        raise FactorError(
                            f"{where}: case {i + 1} has no 'when' but is not the last case"
                        )
                    continue
                unknown = names_in(parse(text, f"{where}, case {i + 1} {part}")) - known
                if unknown:
                    raise FactorError(
                        f"{where}, case {i + 1} {part} {text!r} uses {sorted(unknown)}, which "
                        f"are neither constants nor member variables ({', '.join(VARIABLES)})"
                    )

    @classmethod
    def from_data(cls, entry: Mapping) -> "CustomFactor":
        """
        Returns the CustomFactor described by 'entry', a mapping as stored in a data file
        """
        if isinstance(entry, CustomFactor):
            return entry
        if not isinstance(entry, Mapping):
            raise FactorError(f"A factor must be a mapping, not {type(entry).__name__}")
        allowed = {"name", "strength", "mode", "cases", "constants", "description", "source", "note"}
        extra = set(entry) - allowed
        name = entry.get("name")
        if extra:
            raise FactorError(f"Factor {name!r} has unknown keys {sorted(extra)}")
        missing = {"name", "strength", "mode", "cases"} - set(entry)
        if missing:
            raise FactorError(f"Factor {name!r} is missing {sorted(missing)}")
        cases = entry["cases"]
        if isinstance(cases, (str, Mapping)) or not isinstance(cases, (list, tuple)):
            raise FactorError(f"Factor {name!r}: 'cases' must be a list")
        return cls(
            name=name,
            strength=entry["strength"],
            mode=entry["mode"],
            cases=tuple(_case(name, c) for c in cases),
            constants=_constants(name, entry.get("constants")),
            description=entry.get("description"),
            source=entry.get("source"),
            note=entry.get("note"),
        )

    def constant_values(self) -> dict[str, float]:
        """
        Returns the constants as {name: value}
        """
        return {c.name: c.value for c in self.constants}

    def evaluate(self, **variables: Optional[float]) -> Evaluation:
        """
        Returns the Evaluation of this factor for a member described by 'variables' (any of
        VARIABLES). Raises FactorError if a variable it needs is missing or None, or if no
        case applies.
        """
        unknown = set(variables) - set(VARIABLES)
        if unknown:
            raise FactorError(f"Unknown member variables {sorted(unknown)}")
        values = {**variables, **self.constant_values()}
        for case in self.cases:
            if case.when is None or evaluate(parse(case.when), values):
                tree = parse(case.formula)
                value = evaluate(tree, values)
                return Evaluation(float(value), case.formula, substitute(tree, values), case.when)
        raise FactorError(f"Factor {self.name!r}: none of its cases apply to this member")


def _case(name: str, case: Any) -> Case:
    if isinstance(case, Case):
        return case
    if not isinstance(case, Mapping) or "formula" not in case or set(case) - {"when", "formula"}:
        raise FactorError(f"Factor {name!r}: each case must be a mapping of 'when' and 'formula'")
    formula = case["formula"]
    if isinstance(formula, (int, float)) and not isinstance(formula, bool):
        formula = repr(formula)
    return Case(formula=formula, when=case.get("when"))


def _constants(name: str, constants: Any) -> tuple[Constant, ...]:
    if constants is None:
        return ()
    if isinstance(constants, Mapping):
        items = [{"name": k, "value": v} for k, v in constants.items()]
    elif isinstance(constants, (list, tuple)):
        items = constants
    else:
        raise FactorError(f"Factor {name!r}: 'constants' must be a list or a mapping")
    out = []
    for item in items:
        if isinstance(item, Constant):
            out.append(item)
            continue
        if not isinstance(item, Mapping) or {"name", "value"} - set(item):
            raise FactorError(f"Factor {name!r}: each constant needs a 'name' and a 'value'")
        value = item["value"]
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise FactorError(
                f"Factor {name!r}: constant {item['name']!r} must be a number, not {value!r}"
            )
        published = item.get("published")
        out.append(Constant(item["name"], value, None if published is None else str(published)))
    return tuple(out)


def factors_for(source: Any) -> list[CustomFactor]:
    """
    Returns the CustomFactors in 'source': a grade record from a data file (its 'factors'
    list), a list of factor mappings or CustomFactors, a single one, or None (no factors).
    Every factor is checked as it is read.
    """
    if source is None:
        return []
    if isinstance(source, CustomFactor):
        return [source]
    if isinstance(source, Mapping):
        if "factors" in source:
            return factors_for(source["factors"] or [])
        return [CustomFactor.from_data(source)]
    if isinstance(source, (list, tuple)):
        factors = [CustomFactor.from_data(entry) for entry in source]
        keys = [(f.strength, f.name) for f in factors]
        repeated = {k for k in keys if keys.count(k) > 1}
        if repeated:
            raise FactorError(f"Factors listed more than once for the same strength: {sorted(repeated)}")
        return factors
    raise FactorError(f"Cannot read custom factors from {type(source).__name__}")
