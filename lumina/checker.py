"""Scoped type checker.

Besides reporting diagnostics it annotates the AST for codegen: every
expression gets `.ty`, every resolved name gets `.binding` (which carries the
C name), and calls get `.arg_types`.
"""

import os
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from . import lumina_ast as ast
from . import parser as lparser
from . import tokeniser
from .errors import LuminaError
from .lumina_types import (ANY, ARRAY_ELEMS, BOOL, COLOR, NUM, STR, TEXTURE, VOID,
                           TAny, TArray, TNum, TVec, Typ, compatible)
from .predefined import BUILTINS, KEY_NAMES, SHAPES, VARIABLES


class Severity:
    ERROR = "error"
    WARNING = "warning"


@dataclass
class Diagnostic:
    severity: str
    message: str
    context: str

    def pp(self) -> str:
        return f"[{'ERROR' if self.severity == Severity.ERROR else 'WARNING'}] {self.context} — {self.message}"


@dataclass
class Binding:
    kind: str            # var | param | loopvar | fn | module
    typ: Typ
    cname: str
    line: int = 0
    used: bool = False
    params: List[Tuple[str, Typ]] = field(default_factory=list)  # fn only
    ret: Optional[Typ] = None                                    # fn only, None = not inferred yet
    members: Dict[str, "Binding"] = field(default_factory=dict)  # module only


@dataclass
class FnInfo:
    binding: Binding
    decl: ast.FnDecl
    unit: str  # module name, "" for the main file


@dataclass
class Config:
    width: int = 800
    height: int = 600
    fps: int = 60
    title: str = "Lumina"
    mode: str = "interactive"
    duration: Optional[float] = None
    background: str = "#0f0f19"


@dataclass
class Checked:
    """What codegen needs: config, functions, and top-level code per unit in run order."""
    config: Config
    fns: List[FnInfo]
    units: List[Tuple[str, ast.Program]]
    globals: List[Binding]


VEC_FIELDS = {"x": 0, "y": 1, "z": 2}
PRINTABLE = (TNum, TVec, TArray)


def type_of_annotation(te: ast.TypeExpr) -> Typ:
    if isinstance(te, ast.TPrim):
        return {"Num": NUM, "Str": STR, "Bool": BOOL, "Color": COLOR, "Vec2": TVec(2), "Vec3": TVec(3)}[te.name]
    if isinstance(te, ast.TTuple):
        if len(te.elements) in (2, 3) and all(type_of_annotation(e) == NUM for e in te.elements):
            return TVec(len(te.elements))
        raise LuminaError("Type error", "tuple types must be (Num, Num) or (Num, Num, Num)")
    elem = type_of_annotation(te.element)
    if elem not in ARRAY_ELEMS:
        raise LuminaError("Type error", f"arrays can hold Num, Vec2 or Vec3, not {elem}")
    return TArray(elem)


class Checker:
    def __init__(self):
        self.diags: List[Diagnostic] = []
        self.scopes: List[Dict[str, Binding]] = []
        self.fns: List[FnInfo] = []
        self.globals: List[Binding] = []
        self.ctx = "top level"
        self.line = 0
        self.file = ""
        self.fn: Optional[Binding] = None
        self.quiet = False          # True while inferring return types
        self.top_let = False        # True while checking the value of a top-level let
        self.names_seen: Dict[str, int] = {}
        self.global_cnames = set()

    # -- diagnostics -----------------------------------------------------
    def where(self) -> str:
        loc = f"{self.file} line {self.line}" if self.file else f"line {self.line}"
        return f"{loc}, {self.ctx}"

    def error(self, msg: str):
        if not self.quiet:
            self.diags.append(Diagnostic(Severity.ERROR, msg, self.where()))

    def warn(self, msg: str, line: Optional[int] = None):
        if not self.quiet:
            saved, self.line = self.line, line or self.line
            self.diags.append(Diagnostic(Severity.WARNING, msg, self.where()))
            self.line = saved

    # -- scopes ----------------------------------------------------------
    def lookup(self, name: str) -> Optional[Binding]:
        for scope in reversed(self.scopes):
            if name in scope:
                return scope[name]
        return None

    def push(self):
        self.scopes.append({})

    def pop(self):
        for name, b in self.scopes.pop().items():
            if b.kind == "var" and not b.used:
                self.warn(f"variable '{name}' is defined but never used", b.line)

    def define(self, name: str, kind: str, typ: Typ, prefix: str = "", is_global: bool = False) -> Binding:
        if name in BUILTINS or name in VARIABLES or name in SHAPES:
            self.error(f"'{name}' is a built-in name and can't be redefined")
        elif name in self.scopes[-1]:
            self.error(f"'{name}' is already defined in this scope")
        elif kind == "var" and self.lookup(name) is not None and self.lookup(name).kind != "fn":
            self.warn(f"variable '{name}' shadows an existing binding")
        cname = f"lm_{prefix}{name}"
        if is_global:
            self.global_cnames.add(cname)
        else:  # locals get unique C names (per C function) so `let x = x + 1` reads the outer x
            k = self.names_seen.get(cname, 1 if cname in self.global_cnames else 0) + 1
            self.names_seen[cname] = k
            if k > 1:
                cname = f"{cname}_{k}"
        b = Binding(kind, typ, cname, self.line)
        self.scopes[-1][name] = b
        return b

    # -- expressions -----------------------------------------------------
    def expr(self, e: ast.Expr) -> Typ:
        t = self._expr(e)
        e.ty = t
        return t

    def _expr(self, e: ast.Expr) -> Typ:
        if isinstance(e, (ast.Num, ast.Time)):
            return NUM
        if isinstance(e, ast.Str):
            return STR
        if isinstance(e, ast.Bool):
            return BOOL
        if isinstance(e, ast.ColorLiteral):
            return COLOR
        if isinstance(e, ast.Ident):
            return self.ident(e)
        if isinstance(e, ast.Tuple):
            types = [self.expr(x) for x in e.items]
            if len(types) not in (2, 3):
                self.error("tuples must have 2 or 3 numbers (Vec2 or Vec3)")
                return ANY
            if not all(compatible(t, NUM) for t in types):
                self.error(f"tuple items must be numbers, got ({', '.join(map(str, types))})")
            return TVec(len(types))
        if isinstance(e, ast.Array):
            elem: Typ = ANY
            for x in e.elements:
                t = self.expr(x)
                if isinstance(elem, TAny):
                    elem = t
                elif not compatible(t, elem):
                    self.error(f"array items must all have one type, got {elem} and {t}")
            if not isinstance(elem, TAny) and elem not in ARRAY_ELEMS:
                self.error(f"arrays can hold Num, Vec2 or Vec3, not {elem}")
                return ANY
            return TArray(elem)
        if isinstance(e, ast.Unop):
            t = self.expr(e.expr)
            if e.op == ast.UnOp.NOT:
                if not compatible(t, BOOL):
                    self.error(f"'not' needs a Bool, got {t}")
                return BOOL
            if not (compatible(t, NUM) or isinstance(t, TVec)):
                self.error(f"unary '-' needs a Num or vector, got {t}")
                return ANY
            return t
        if isinstance(e, ast.Binop):
            return self.binop(e)
        if isinstance(e, ast.Call):
            return self.call(e)
        if isinstance(e, ast.Access):
            return self.access(e)
        self.error("unsupported expression")
        return ANY

    def ident(self, e: ast.Ident) -> Typ:
        b = self.lookup(e.name)
        if b is not None:
            if b.kind == "fn":
                self.error(f"'{e.name}' is a function; call it with ()")
                return ANY
            if b.kind == "module":
                self.error(f"'{e.name}' is a module; use {e.name}.name")
                return ANY
            b.used = True
            e.binding = b
            return b.typ
        if e.name in VARIABLES:
            return VARIABLES[e.name][1]
        self.error(f"undefined variable '{e.name}'")
        return ANY

    def binop(self, e: ast.Binop) -> Typ:
        lt, rt = self.expr(e.left), self.expr(e.right)
        op = e.op
        if isinstance(lt, TAny) or isinstance(rt, TAny):
            return BOOL if op not in (ast.BinOp.ADD, ast.BinOp.SUB, ast.BinOp.MUL, ast.BinOp.DIV) else ANY
        if op in (ast.BinOp.ADD, ast.BinOp.SUB):
            if lt == rt and (lt == NUM or isinstance(lt, TVec)):
                return lt
        elif op == ast.BinOp.MUL:
            if lt == NUM and rt == NUM:
                return NUM
            if isinstance(lt, TVec) and rt == NUM:
                return lt
            if lt == NUM and isinstance(rt, TVec):
                return rt
        elif op == ast.BinOp.DIV:
            if rt == NUM and (lt == NUM or isinstance(lt, TVec)):
                return lt
        elif op in (ast.BinOp.LT, ast.BinOp.GT, ast.BinOp.LTEQ, ast.BinOp.GTEQ):
            if lt == NUM and rt == NUM:
                return BOOL
        elif op in (ast.BinOp.EQ, ast.BinOp.NOT_EQ):
            if lt == rt and lt in (NUM, BOOL, STR, COLOR) or (lt == rt and isinstance(lt, TVec)):
                return BOOL
        elif op in (ast.BinOp.AND, ast.BinOp.OR):
            if lt == BOOL and rt == BOOL:
                return BOOL
        self.error(f"'{op}' can't be used with {lt} and {rt}")
        return BOOL if op in (ast.BinOp.LT, ast.BinOp.GT, ast.BinOp.LTEQ, ast.BinOp.GTEQ,
                              ast.BinOp.EQ, ast.BinOp.NOT_EQ, ast.BinOp.AND, ast.BinOp.OR) else ANY

    def call(self, e: ast.Call) -> Typ:
        label = f"{e.module}.{e.name}" if e.module else e.name
        if e.name in SHAPES and not e.module:
            self.error(f"{e.name}(...) is a shape; use it with draw, e.g. draw {e.name}(...)")
            return VOID
        pos = e.pos_args()
        types = [self.expr(a) for a in pos]
        for na in e.named_args():
            self.expr(na.expr)
        e.arg_types = types

        user = None
        if e.module:
            mod = self.lookup(e.module)
            if mod is None or mod.kind != "module":
                self.error(f"'{e.module}' is not an imported module")
                return ANY
            mod.used = True
            user = mod.members.get(e.name)
            if user is None or user.kind != "fn":
                self.error(f"module '{e.module}' has no function '{e.name}'")
                return ANY
        elif e.name not in BUILTINS:
            user = self.lookup(e.name)
            if user is None:
                self.error(f"undefined function '{e.name}'")
                return ANY
            if user.kind != "fn":
                self.error(f"'{e.name}' is not a function")
                return ANY

        if user is not None:
            user.used = True
            e.binding = user
            if e.named_args():
                self.error(f"'{label}' takes no named arguments")
            if len(pos) != len(user.params):
                self.error(f"function '{label}' expects {len(user.params)} argument(s), got {len(pos)}")
            for i, (t, (pname, pt)) in enumerate(zip(types, user.params)):
                if not compatible(t, pt):
                    self.error(f"argument {i + 1} ('{pname}') of '{label}' must be {pt}, got {t}")
            return user.ret if user.ret is not None else ANY

        b = BUILTINS[e.name]
        if e.named_args():
            self.error(f"'{e.name}' takes no named arguments")
        if e.name == "print":
            for t in types:
                if not (isinstance(t, PRINTABLE) or t in (BOOL, STR, COLOR, ANY)):
                    self.error(f"print can't show a {t}")
            return VOID
        if e.name == "load_texture" and not self.top_let:
            self.error("load_texture can only be used in a top-level let, e.g. let tex = load_texture(\"a.png\")")
        if e.name.startswith("is_key_") and pos and isinstance(pos[0], ast.Str) \
                and pos[0].value.lower() not in KEY_NAMES:
            self.error(f"unknown key name \"{pos[0].value}\" (use e.g. \"space\", \"left\", \"a\", \"1\")")
        arities = sorted({len(p) for p, _ in b.sigs})
        same_arity = [s for s in b.sigs if len(s[0]) == len(types)]
        if not same_arity:
            want = " or ".join(map(str, arities))
            self.error(f"function '{e.name}' expects {want} argument(s), got {len(types)}")
            return b.sigs[0][1]
        for params, ret in same_arity:
            if all(compatible(t, p) for t, p in zip(types, params)):
                if isinstance(ret, TArray) and isinstance(ret.elem, TAny):
                    return ANY
                return ret
        want = " or ".join("(" + ", ".join(map(str, p)) + ")" for p, _ in same_arity)
        self.error(f"'{e.name}' expects {want}, got ({', '.join(map(str, types))})")
        return same_arity[0][1]

    def module_member(self, base: ast.Expr, sfx: List[ast.AccessSuffix]) -> Optional[Binding]:
        """`mod.name` -> the member binding (or None if base is not a module)."""
        if not isinstance(base, ast.Ident):
            return None
        b = self.lookup(base.name)
        if b is None or b.kind != "module":
            return None
        b.used = True
        if not sfx or not isinstance(sfx[0], ast.Field) or sfx[0].name not in b.members \
                or b.members[sfx[0].name].kind == "fn":
            self.error(f"module '{base.name}' has no variable "
                       f"'{sfx[0].name if sfx and isinstance(sfx[0], ast.Field) else '?'}'")
            return Binding("var", ANY, "0")
        m = b.members[sfx[0].name]
        m.used = True
        return m

    def access(self, e: ast.Access) -> Typ:
        member = self.module_member(e.base, e.suffixes)
        if member is not None:
            e.member = member
            t = member.typ
            rest = e.suffixes[1:]
        else:
            t = self.expr(e.base)
            rest = e.suffixes
        for s in rest:
            t = self.suffix(t, s)
        return t

    def suffix(self, t: Typ, s: ast.AccessSuffix) -> Typ:
        if isinstance(t, TAny):
            if isinstance(s, ast.Index):
                self.expr(s.expr)
            return ANY
        if isinstance(s, ast.Field):
            if isinstance(t, TVec) and VEC_FIELDS.get(s.name, 9) < t.n:
                return NUM
            self.error(f"{t} has no field '{s.name}'")
            return ANY
        it = self.expr(s.expr)
        if not compatible(it, NUM):
            self.error(f"index must be a Num, got {it}")
        if isinstance(t, TArray):
            return t.elem
        if isinstance(t, TVec):
            if isinstance(s.expr, ast.Num) and s.expr.value in range(t.n):
                return NUM
            self.error(f"a {t} can only be indexed with a constant 0..{t.n - 1}; use .x/.y/.z")
            return ANY
        self.error(f"{t} can't be indexed")
        return ANY

    # -- statements ------------------------------------------------------
    def block(self, stmts: List):
        self.push()
        for s in stmts:
            self.stmt(s)
        self.pop()

    def stmt(self, s):
        self.line = getattr(s, "line", self.line)
        if isinstance(s, ast.Let):
            self.let(s, prefix="", is_global=False)
        elif isinstance(s, ast.Assign):
            self.assign(s)
        elif isinstance(s, ast.Draw):
            self.draw(s.expr)
        elif isinstance(s, ast.Return):
            self.ret(s)
        elif isinstance(s, ast.If):
            if not compatible(self.expr(s.cond), BOOL):
                self.error(f"if condition must be a Bool, got {s.cond.ty}")
            self.block(s.then_body)
            if s.else_body is not None:
                self.block(s.else_body)
        elif isinstance(s, ast.For):
            self.for_loop(s)
        elif isinstance(s, ast.ExprStmt):
            if not isinstance(s.expr, ast.Call):
                self.expr(s.expr)
                self.error("this expression does nothing on its own (did you mean an assignment?)")
            else:
                self.expr(s.expr)

    def let(self, s: ast.Let, prefix: str, is_global: bool):
        self.top_let = is_global
        t = self.expr(s.expr)
        self.top_let = False
        if s.type_annotation is not None:
            try:
                ann = type_of_annotation(s.type_annotation)
            except LuminaError as err:
                self.error(err.message)
                ann = ANY
            if isinstance(t, TArray) and isinstance(t.elem, TAny) and isinstance(ann, TArray):
                t = ann
            elif not compatible(t, ann):
                self.error(f"'{s.name}' is declared {ann} but its value is {t}")
            t = ann if not isinstance(ann, TAny) else t
        if isinstance(t, TArray) and isinstance(t.elem, TAny):
            t = TArray(NUM)  # empty array without annotation
        if t == VOID:
            self.error(f"the value of '{s.name}' has no value (the function returns nothing)")
            t = ANY
        b = self.define(s.name, "var", t, prefix, is_global)
        s.binding = b
        if is_global and not self.quiet:
            self.globals.append(b)

    def assign(self, s: ast.Assign):
        acc = s.accessor
        b = self.lookup(acc.name)
        if b is not None and b.kind == "module":
            m = self.module_member(ast.Ident(acc.name), acc.suffixes)
            b, sfx = m, acc.suffixes[1:]
        else:
            sfx = acc.suffixes
        if b is None:
            self.error(f"undefined variable '{acc.name}'"
                       + (" (built-ins can't be assigned)" if acc.name in VARIABLES else ""))
            self.expr(s.expr)
            return
        if b.kind == "fn":
            self.error(f"'{acc.name}' is a function and can't be assigned")
            self.expr(s.expr)
            return
        acc.binding = b
        acc.resolved_suffixes = sfx
        if s.op != ast.AssignOp.SET or sfx:
            b.used = True
        t = b.typ
        for x in sfx:
            t = self.suffix(t, x)
        rt = self.expr(s.expr)
        if isinstance(t, TArray) and not sfx:
            self.error("arrays can't be reassigned; change them with push(...) or xs[i] = ...")
        elif s.op == ast.AssignOp.SET:
            if not compatible(rt, t):
                self.error(f"can't assign {rt} to '{acc.name}' ({t})")
        elif not (isinstance(t, TAny) or isinstance(rt, TAny) or (t == rt and (t == NUM or isinstance(t, TVec)))):
            self.error(f"'{s.op}' needs matching numbers or vectors, got {t} and {rt}")
        s.lhs_type = t

    def draw(self, e: ast.Expr):
        if not isinstance(e, ast.Call) or e.name not in SHAPES or e.module:
            self.expr(e) if not isinstance(e, ast.Call) else None
            self.error(f"draw needs a shape: {', '.join(SHAPES)}")
            return
        shape = SHAPES[e.name]
        types = [self.expr(a) for a in e.pos_args()]
        if len(types) != len(shape.params):
            self.error(f"{e.name} expects {len(shape.params)} argument(s), got {len(types)}")
        for i, (t, p) in enumerate(zip(types, shape.params)):
            if not compatible(t, p):
                self.error(f"argument {i + 1} of {e.name} must be {p}, got {t}")
        for na in e.named_args():
            t = self.expr(na.expr)
            if na.name not in shape.named:
                self.error(f"{e.name} has no option '{na.name}' (options: {', '.join(shape.named)})")
            elif not compatible(t, shape.named[na.name][0]):
                self.error(f"{e.name} option '{na.name}' must be {shape.named[na.name][0]}, got {t}")
        e.ty = VOID

    def ret(self, s: ast.Return):
        if self.fn is None:
            self.error("'return' can only be used inside a function")
            if s.expr is not None:
                self.expr(s.expr)
            return
        t = self.expr(s.expr) if s.expr is not None else VOID
        if isinstance(t, TArray) or t == TEXTURE:
            self.error(f"functions can't return a {t}")
        if self.quiet:
            if self.fn.ret is None and not isinstance(t, TAny):
                self.fn.ret = t
        elif self.fn.ret is not None and not compatible(t, self.fn.ret):
            self.error(f"function returns {t} here but {self.fn.ret} elsewhere")

    def for_loop(self, s: ast.For):
        it = s.iterable
        s.is_range = isinstance(it, ast.Call) and it.name == "range" and not it.module
        t = self.expr(it)
        if s.is_range:
            elem = NUM
        elif isinstance(t, TArray):
            elem = t.elem
        else:
            if not isinstance(t, TAny):
                self.error(f"for-in needs an array or range(a, b), got {t}")
            elem = ANY
        self.push()
        s.binding = self.define(s.var, "loopvar", elem)
        for x in s.body:
            self.stmt(x)
        self.pop()

    # -- functions and programs ------------------------------------------
    def declare_fn(self, fn: ast.FnDecl, prefix: str, unit: str):
        self.line = fn.line
        if fn.name in BUILTINS or fn.name in SHAPES or fn.name in VARIABLES:
            self.error(f"function '{fn.name}' conflicts with a built-in of the same name")
            return
        if fn.name in self.scopes[-1]:
            self.error(f"'{fn.name}' is already defined")
            return
        params = []
        seen = set()
        for pname, te in fn.params:
            if pname in seen:
                self.error(f"duplicate parameter name '{pname}' in '{fn.name}'")
            seen.add(pname)
            try:
                pt = type_of_annotation(te) if te is not None else NUM
            except LuminaError as err:
                self.error(err.message)
                pt = ANY
            params.append((pname, pt))
        b = Binding("fn", ANY, f"lm_{prefix}{fn.name}", fn.line, params=params)
        self.scopes[-1][fn.name] = b
        self.fns.append(FnInfo(b, fn, unit))

    def check_fn_body(self, info: FnInfo):
        fn, b = info.decl, info.binding
        self.ctx, self.line, self.fn = f"function '{fn.name}'", fn.line, b
        self.names_seen = {}
        self.push()
        for pname, pt in b.params:
            pb = self.define(pname, "param", pt)
            pb.used = True
        fn.param_bindings = list(self.scopes[-1].values())
        for s in fn.body:
            self.stmt(s)
        self.pop()
        self.fn, self.ctx = None, "top level"

    def check_unit(self, prog: ast.Program, prefix: str, unit: str, is_module: bool):
        """Check one file's top level. Functions are already declared in the current scope."""
        for item in prog.items:
            self.line = getattr(item, "line", self.line)
            if isinstance(item, ast.FnDecl):
                continue
            if is_module and not isinstance(item, ast.Let):
                self.error("a module can only contain fn and let")
                continue
            if isinstance(item, ast.Let):
                self.let(item, prefix, is_global=True)
            elif isinstance(item, ast.LoopBlock):
                self.ctx = "loop block"
                self.block(item.body)
            elif isinstance(item, ast.EventBlock):
                self.ctx = "event block"
                if not compatible(self.expr(item.trigger), BOOL):
                    self.error(f"'on' needs a Bool condition, e.g. on mouse_clicked(), got {item.trigger.ty}")
                self.block(item.body)
            elif isinstance(item, ast.TimeBlock):
                self.ctx = "time block"
                if not compatible(self.expr(item.interval), NUM):
                    self.error(f"'every' needs a time like 500ms or 2s, got {item.interval.ty}")
                elif isinstance(item.interval, (ast.Num, ast.Time)) and \
                        (item.interval.value if isinstance(item.interval, ast.Num) else item.interval.seconds) <= 0:
                    self.error("'every' interval must be greater than 0")
                self.block(item.body)
            else:
                self.stmt(item)
            self.ctx = "top level"

    def check_unit_and_functions(self, prog: ast.Program, prefix: str, unit: str,
                                 is_module: bool, infos: List[FnInfo]):
        """Globals and function return types depend on each other, so run two quiet
        passes to infer them, then one real pass that reports diagnostics."""
        self.quiet = True
        for _ in range(2):
            self.names_seen = {}
            self.check_unit(prog, prefix, unit, is_module)
            for info in infos:
                self.check_fn_body(info)
            for item in prog.items:
                if isinstance(item, ast.Let):
                    self.scopes[-1].pop(item.name, None)
        self.quiet = False
        for info in infos:
            if info.binding.ret is None:
                info.binding.ret = VOID
        self.names_seen = {}
        self.check_unit(prog, prefix, unit, is_module)
        for info in infos:
            self.check_fn_body(info)

    def load_module(self, imp: ast.Import, base_dir: str) -> Optional[Binding]:
        path = os.path.join(base_dir, imp.from_path)
        try:
            with open(path, encoding="utf-8") as f:
                mod = lparser.parse(tokeniser.tokenise(f.read()))
        except OSError:
            self.error(f"can't open module '{imp.from_path}'")
            return None
        except LuminaError as err:
            self.error(f"in module '{imp.from_path}': {err.message}")
            return None
        if mod.imports or mod.config:
            self.error(f"module '{imp.from_path}' can't have import or config")
        saved_file, self.file = self.file, imp.from_path
        prefix = f"{imp.name}__"
        self.push()
        n_fns = len(self.fns)
        for item in mod.items:
            if isinstance(item, ast.FnDecl):
                self.declare_fn(item, prefix, imp.name)
        self.check_unit_and_functions(mod, prefix, imp.name, True, self.fns[n_fns:])
        members = self.scopes.pop()
        self.file = saved_file
        self.units.append((imp.name, mod))
        return Binding("module", ANY, "", imp.line, members=members)

    def check_config(self, items) -> Config:
        cfg = Config()
        seen = set()
        for key, v in items:
            if key in seen:
                self.error(f"duplicate config key '{key}'")
            seen.add(key)
            if key in ("width", "height", "fps"):
                if isinstance(v, ast.Num) and v.value > 0 and v.value.is_integer():
                    setattr(cfg, key, int(v.value))
                else:
                    self.error(f"config '{key}' must be a whole number greater than 0")
            elif key == "title":
                if isinstance(v, ast.Str):
                    cfg.title = v.value
                else:
                    self.error("config 'title' must be a string")
            elif key == "mode":
                if isinstance(v, ast.Ident) and v.name in ("interactive", "render"):
                    cfg.mode = v.name
                else:
                    self.error("config 'mode' must be interactive or render")
            elif key == "duration":
                secs = v.seconds if isinstance(v, ast.Time) else v.value if isinstance(v, ast.Num) else None
                if secs is None or secs <= 0:
                    self.error("config 'duration' must be a time greater than 0, e.g. 10s")
                else:
                    cfg.duration = secs
            elif key == "background":
                if isinstance(v, ast.ColorLiteral):
                    cfg.background = v.value
                else:
                    self.error("config 'background' must be a color like #000000")
            else:
                self.warn(f"unknown config key '{key}' is ignored")
        if cfg.mode == "render" and cfg.duration is None:
            self.error("config 'duration' is required when mode is render")
        if cfg.mode != "render" and cfg.duration is not None:
            self.warn("config 'duration' is ignored unless mode = render")
        return cfg

    def check_program(self, prog: ast.Program, base_dir: str) -> Checked:
        self.units: List[Tuple[str, ast.Program]] = []
        self.push()  # global scope
        cfg = self.check_config(prog.config)
        for imp in prog.imports:
            self.line = imp.line
            if imp.name in self.scopes[-1] or imp.name in BUILTINS or imp.name in VARIABLES:
                self.error(f"import name '{imp.name}' is already used")
                continue
            m = self.load_module(imp, base_dir)
            if m is not None:
                self.scopes[-1][imp.name] = m
        n_fns = len(self.fns)
        for item in prog.items:
            if isinstance(item, ast.FnDecl):
                self.declare_fn(item, "", "")
        self.check_unit_and_functions(prog, "", "", False, self.fns[n_fns:])
        for name, b in self.scopes[-1].items():
            if b.kind == "var" and not b.used:
                self.warn(f"variable '{name}' is defined but never used", b.line)
            if b.kind == "module" and not b.used:
                self.warn(f"import '{name}' is never used", b.line)
        self.units.append(("", prog))
        return Checked(cfg, self.fns, self.units, self.globals)


def check(prog: ast.Program, base_dir: str = ".") -> Tuple[List[Diagnostic], Checked]:
    c = Checker()
    checked = c.check_program(prog, base_dir)
    errors = [d for d in c.diags if d.severity == Severity.ERROR]
    warnings = [d for d in c.diags if d.severity == Severity.WARNING]
    return errors + warnings, checked


def print_diagnostics(diags: List[Diagnostic]) -> None:
    if not diags:
        print("[OK] No issues found.")
        return
    n_err = sum(d.severity == Severity.ERROR for d in diags)
    print(f"{n_err} error(s), {len(diags) - n_err} warning(s)\n")
    for d in diags:
        print(d.pp())
