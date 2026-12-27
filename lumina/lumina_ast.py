"""Abstract syntax tree for Lumina.

The parser sets `line` on every statement and top-level item. The checker
sets `ty` (a lumina_types.Typ) on every expression and `binding` on names it
resolves; codegen reads both.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, List, Optional, Tuple as PyTuple, Union


# Type expressions (annotations written in source)
@dataclass
class TPrim:
    name: str  # Num, Str, Bool, Color, Vec2, Vec3


@dataclass
class TArray:
    element: "TypeExpr"


@dataclass
class TTuple:
    elements: List["TypeExpr"]


TypeExpr = Union[TPrim, TArray, TTuple]


# Operators
class BinOp:
    ADD, SUB, MUL, DIV = "+", "-", "*", "/"
    EQ, NOT_EQ, LT, GT, LTEQ, GTEQ = "==", "!=", "<", ">", "<=", ">="
    AND, OR = "and", "or"


class UnOp:
    NEG, NOT = "-", "not"


class AssignOp:
    SET, PLUS_SET, MINUS_SET = "=", "+=", "-="


# Expressions
@dataclass
class Num:
    value: float


@dataclass
class Str:
    value: str


@dataclass
class Bool:
    value: bool


@dataclass
class ColorLiteral:
    value: str  # "#rrggbb" or "#rrggbbaa"


@dataclass
class Time:
    seconds: float
    text: str


@dataclass
class Ident:
    name: str


@dataclass
class Tuple:
    items: List[Any]


@dataclass
class Array:
    elements: List[Any]


@dataclass
class Binop:
    op: str
    left: Any
    right: Any


@dataclass
class Unop:
    op: str
    expr: Any


@dataclass
class PosArg:
    expr: Any


@dataclass
class NameArg:
    name: str
    expr: Any


CallArg = Union[PosArg, NameArg]


@dataclass
class Call:
    name: str
    args: List[CallArg]
    module: Optional[str] = None  # set for `mod.fn(...)`

    def pos_args(self) -> List[Any]:
        return [a.expr for a in self.args if isinstance(a, PosArg)]

    def named_args(self) -> List[NameArg]:
        return [a for a in self.args if isinstance(a, NameArg)]


@dataclass
class Field:
    name: str


@dataclass
class Index:
    expr: Any


AccessSuffix = Union[Field, Index]


@dataclass
class Access:
    base: Any
    suffixes: List[AccessSuffix]


Expr = Any


# Statements
@dataclass
class Accessor:
    """Assignment target: a name followed by .field / [index] suffixes."""
    name: str
    suffixes: List[AccessSuffix]


@dataclass
class Let:
    name: str
    type_annotation: Optional[TypeExpr]
    expr: Expr


@dataclass
class Return:
    expr: Optional[Expr]


@dataclass
class Draw:
    expr: Expr


@dataclass
class If:
    cond: Expr
    then_body: List[Any]
    else_body: Optional[List[Any]]


@dataclass
class For:
    var: str
    iterable: Expr
    body: List[Any]


@dataclass
class Assign:
    accessor: Accessor
    op: str
    expr: Expr


@dataclass
class ExprStmt:
    expr: Expr


STMT_TYPES = (Let, Return, Draw, If, For, Assign, ExprStmt)


# Top level
@dataclass
class FnDecl:
    name: str
    params: List[PyTuple[str, Optional[TypeExpr]]]
    body: List[Any]


@dataclass
class EventBlock:
    trigger: Expr
    body: List[Any]


@dataclass
class TimeBlock:
    interval: Expr
    body: List[Any]


@dataclass
class LoopBlock:
    body: List[Any]


@dataclass
class Import:
    name: str
    from_path: str


@dataclass
class Program:
    imports: List[Import]
    config: List[PyTuple[str, Expr]]
    items: List[Any]


# Pretty printer (used by --debug)
def pp_type_expr(te: TypeExpr) -> str:
    if isinstance(te, TPrim):
        return te.name
    if isinstance(te, TArray):
        return f"[{pp_type_expr(te.element)}]"
    return "(" + ", ".join(pp_type_expr(e) for e in te.elements) + ")"


def pp_suffixes(suffixes: List[AccessSuffix]) -> str:
    return "".join(f".{s.name}" if isinstance(s, Field) else f"[{pp_expr(s.expr)}]" for s in suffixes)


def pp_expr(e: Expr) -> str:
    if isinstance(e, Num):
        return str(int(e.value)) if e.value.is_integer() else str(e.value)
    if isinstance(e, Str):
        return f'"{e.value}"'
    if isinstance(e, Bool):
        return "true" if e.value else "false"
    if isinstance(e, (ColorLiteral,)):
        return e.value
    if isinstance(e, Time):
        return e.text
    if isinstance(e, Ident):
        return e.name
    if isinstance(e, Tuple):
        return "(" + ", ".join(pp_expr(x) for x in e.items) + ")"
    if isinstance(e, Array):
        return "[" + ", ".join(pp_expr(x) for x in e.elements) + "]"
    if isinstance(e, Binop):
        return f"({pp_expr(e.left)} {e.op} {pp_expr(e.right)})"
    if isinstance(e, Unop):
        return f"({e.op}{' ' if e.op == UnOp.NOT else ''}{pp_expr(e.expr)})"
    if isinstance(e, Call):
        args = [pp_expr(a.expr) if isinstance(a, PosArg) else f"{a.name}={pp_expr(a.expr)}" for a in e.args]
        name = f"{e.module}.{e.name}" if e.module else e.name
        return f"{name}({', '.join(args)})"
    if isinstance(e, Access):
        return pp_expr(e.base) + pp_suffixes(e.suffixes)
    return "?"


def pp_block(stmts: List[Any], indent: int) -> str:
    return "\n".join(pp_stmt(s, indent) for s in stmts)


def pp_stmt(s: Any, indent: int = 0) -> str:
    pad = "  " * indent
    if isinstance(s, Let):
        ann = f": {pp_type_expr(s.type_annotation)}" if s.type_annotation else ""
        return f"{pad}let {s.name}{ann} = {pp_expr(s.expr)}"
    if isinstance(s, Return):
        return f"{pad}return {pp_expr(s.expr) if s.expr is not None else ''}".rstrip()
    if isinstance(s, Draw):
        return f"{pad}draw {pp_expr(s.expr)}"
    if isinstance(s, If):
        out = f"{pad}if ({pp_expr(s.cond)}) {{\n{pp_block(s.then_body, indent + 1)}\n{pad}}}"
        if s.else_body is not None:
            out += f" else {{\n{pp_block(s.else_body, indent + 1)}\n{pad}}}"
        return out
    if isinstance(s, For):
        return f"{pad}for {s.var} in {pp_expr(s.iterable)} {{\n{pp_block(s.body, indent + 1)}\n{pad}}}"
    if isinstance(s, Assign):
        return f"{pad}{s.accessor.name}{pp_suffixes(s.accessor.suffixes)} {s.op} {pp_expr(s.expr)}"
    if isinstance(s, ExprStmt):
        return pad + pp_expr(s.expr)
    return pad + "?"


def pp_program(p: Program) -> str:
    parts = [f'import {i.name} from "{i.from_path}"' for i in p.imports]
    if p.config:
        parts.append("config {\n" + "\n".join(f"  {k} = {pp_expr(v)}" for k, v in p.config) + "\n}")
    for t in p.items:
        if isinstance(t, FnDecl):
            params = ", ".join(f"{n}: {pp_type_expr(te)}" if te else n for n, te in t.params)
            parts.append(f"fn {t.name}({params}) {{\n{pp_block(t.body, 1)}\n}}")
        elif isinstance(t, EventBlock):
            parts.append(f"on {pp_expr(t.trigger)} {{\n{pp_block(t.body, 1)}\n}}")
        elif isinstance(t, TimeBlock):
            parts.append(f"every {pp_expr(t.interval)} {{\n{pp_block(t.body, 1)}\n}}")
        elif isinstance(t, LoopBlock):
            parts.append(f"loop {{\n{pp_block(t.body, 1)}\n}}")
        else:
            parts.append(pp_stmt(t))
    return "\n\n".join(parts)
