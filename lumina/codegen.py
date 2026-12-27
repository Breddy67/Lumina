"""C code generation. Works on the AST after checker.check() has annotated it."""

import os
from typing import List, Optional

from . import lumina_ast as ast
from .checker import Checked, Config
from .lumina_types import BOOL, COLOR, NUM, STR, TEXTURE, VOID, TArray, TVec, Typ
from .predefined import BUILTINS, SHAPES, VARIABLES

RUNTIME = os.path.join(os.path.dirname(os.path.abspath(__file__)), "runtime.c")
FIELDS = "xyz"
WINDOW_CHECK = '    if (!IsWindowReady()) { fprintf(stderr, "lumina: could not open a window\\n"); return 1; }'


def ctype(t: Typ) -> str:
    if isinstance(t, TArray):
        return "rt_vec *"
    if isinstance(t, TVec):
        return f"Vector{t.n}"
    return {NUM: "float", BOOL: "bool", STR: "const char *", COLOR: "Color",
            TEXTURE: "Texture2D", VOID: "void"}.get(t, "float")


def zero_value(t: Typ) -> str:
    if t == NUM:
        return "0.0f"
    if t == BOOL:
        return "false"
    if t == STR:
        return '""'
    return f"({ctype(t)}){{0}}"


def c_float(f: float) -> str:
    return f"{int(f)}.0f" if f.is_integer() and abs(f) < 1e15 else f"{f!r}f"


def c_string(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'


def c_color(hex_str: str) -> str:
    h = hex_str.lstrip("#")
    parts = [int(h[i:i + 2], 16) for i in range(0, len(h), 2)] + ([255] if len(h) == 6 else [])
    return "(Color){ " + ", ".join(map(str, parts)) + " }"


def elem_size(t: Typ) -> str:
    return f"sizeof({ctype(t.elem if isinstance(t, TArray) else NUM)})"


class Gen:
    def __init__(self, checked: Checked):
        self.checked = checked
        self.cfg: Config = checked.config
        self.tmp = 0
        self.line = 0
        self.global_strs = {id(b) for b in checked.globals if b.typ == STR}

    def fresh(self, base: str) -> str:
        self.tmp += 1
        return f"rt_{base}{self.tmp}"

    # -- expressions -----------------------------------------------------
    def ex(self, e: ast.Expr) -> str:
        if isinstance(e, ast.Num):
            return c_float(e.value)
        if isinstance(e, ast.Time):
            return c_float(e.seconds)
        if isinstance(e, ast.Str):
            return c_string(e.value)
        if isinstance(e, ast.Bool):
            return "true" if e.value else "false"
        if isinstance(e, ast.ColorLiteral):
            return c_color(e.value)
        if isinstance(e, ast.Ident):
            b = getattr(e, "binding", None)
            return b.cname if b is not None else VARIABLES[e.name][0]
        if isinstance(e, ast.Tuple):
            return f"(Vector{len(e.items)}){{ {', '.join(self.ex(x) for x in e.items)} }}"
        if isinstance(e, ast.Array):
            t = e.ty
            if not e.elements:
                return f"rt_vec_from({elem_size(t)}, 0, NULL)"
            items = ", ".join(self.ex(x) for x in e.elements)
            return f"rt_vec_from({elem_size(t)}, {len(e.elements)}, ({ctype(t.elem)}[]){{ {items} }})"
        if isinstance(e, ast.Unop):
            inner = self.ex(e.expr)
            if e.op == ast.UnOp.NOT:
                return f"(!{inner})"
            if isinstance(e.ty, TVec):
                return f"Vector{e.ty.n}Negate({inner})"
            return f"(-{inner})"
        if isinstance(e, ast.Binop):
            return self.binop(e)
        if isinstance(e, ast.Call):
            return self.call(e)
        if isinstance(e, ast.Access):
            member = getattr(e, "member", None)
            if member is not None:
                return self.suffixes(member.cname, member.typ, e.suffixes[1:])
            return self.suffixes(self.ex(e.base), e.base.ty, e.suffixes)
        raise AssertionError(f"codegen: unexpected expression {e!r}")

    def suffixes(self, base: str, t: Typ, sfx: List[ast.AccessSuffix]) -> str:
        out = base
        for s in sfx:
            if isinstance(s, ast.Field):
                out, t = f"{out}.{s.name}", NUM
            elif isinstance(t, TVec):
                out, t = f"{out}.{FIELDS[int(s.expr.value)]}", NUM
            else:
                elem = t.elem
                out = f"(*({ctype(elem)} *)rt_at({out}, {self.ex(s.expr)}, {self.line}))"
                t = elem
        return out

    def binop(self, e: ast.Binop) -> str:
        l, r = self.ex(e.left), self.ex(e.right)
        lt, rt = e.left.ty, e.right.ty
        op = e.op
        if isinstance(lt, TVec) or isinstance(rt, TVec):
            n = lt.n if isinstance(lt, TVec) else rt.n
            v = f"Vector{n}"
            if op == ast.BinOp.ADD:
                return f"{v}Add({l}, {r})"
            if op == ast.BinOp.SUB:
                return f"{v}Subtract({l}, {r})"
            if op == ast.BinOp.MUL:
                return f"{v}Scale({l}, {r})" if isinstance(lt, TVec) else f"{v}Scale({r}, {l})"
            if op == ast.BinOp.DIV:
                return f"{v}Scale({l}, 1.0f / ({r}))"
            if op == ast.BinOp.EQ:
                return f"({v}Equals({l}, {r}) != 0)"
            return f"({v}Equals({l}, {r}) == 0)"
        if lt == STR and op in (ast.BinOp.EQ, ast.BinOp.NOT_EQ):
            return f"(strcmp({l}, {r}) {op} 0)"
        if lt == COLOR and op in (ast.BinOp.EQ, ast.BinOp.NOT_EQ):
            return f"({'' if op == ast.BinOp.EQ else '!'}rt_color_eq({l}, {r}))"
        c_op = {ast.BinOp.AND: "&&", ast.BinOp.OR: "||"}.get(op, op)
        return f"({l} {c_op} {r})"

    def call(self, e: ast.Call) -> str:
        args = [self.ex(a) for a in e.pos_args()]
        b = getattr(e, "binding", None)
        if b is not None:
            return f"{b.cname}({', '.join(args)})"
        return BUILTINS[e.name].emit(args, e.arg_types)

    def lvalue(self, acc: ast.Accessor) -> str:
        return self.suffixes(acc.binding.cname, acc.binding.typ, acc.resolved_suffixes)

    # -- statements ------------------------------------------------------
    def block(self, stmts: List, depth: int) -> List[str]:
        out: List[str] = []
        for s in stmts:
            out.extend(self.stmt(s, depth))
        return out

    def stmt(self, s, depth: int) -> List[str]:
        pad = "    " * depth
        self.line = getattr(s, "line", self.line)
        if isinstance(s, ast.Let):
            line = f"{pad}{ctype(s.binding.typ)} {s.binding.cname} = {self.ex(s.expr)};"
            # the checker already warned about an unused variable; keep gcc quiet about it
            return [line] if s.binding.used else [line, f"{pad}(void){s.binding.cname};"]
        if isinstance(s, ast.Assign):
            return [pad + self.assign(s)]
        if isinstance(s, ast.Draw):
            return [pad + self.draw(s.expr) + ";"]
        if isinstance(s, ast.Return):
            return [f"{pad}return{'' if s.expr is None else ' ' + self.ex(s.expr)};"]
        if isinstance(s, ast.If):
            return self.if_stmt(s, depth)
        if isinstance(s, ast.For):
            return self.for_stmt(s, depth)
        if isinstance(s, ast.ExprStmt):
            if isinstance(s.expr, ast.Call) and s.expr.name == "print" and not s.expr.module \
                    and getattr(s.expr, "binding", None) is None:
                return [pad + self.print_call(s.expr)]
            return [f"{pad}{self.ex(s.expr)};"]
        raise AssertionError(f"codegen: unexpected statement {s!r}")

    def assign(self, s: ast.Assign) -> str:
        lhs = self.lvalue(s.accessor)
        rhs = self.ex(s.expr)
        t = s.lhs_type
        if s.op == ast.AssignOp.SET:
            if t == STR and not s.accessor.resolved_suffixes and id(s.accessor.binding) in self.global_strs:
                return f"rt_set_str(&{lhs}, {rhs});"
            return f"{lhs} = {rhs};"
        if isinstance(t, TVec):
            fn = "Add" if s.op == ast.AssignOp.PLUS_SET else "Subtract"
            return f"{lhs} = Vector{t.n}{fn}({lhs}, {rhs});"
        return f"{lhs} {s.op} {rhs};"

    def draw(self, e: ast.Call) -> str:
        shape = SHAPES[e.name]
        args = [self.ex(a) for a in e.pos_args()]
        named = {k: default for k, (_, default) in shape.named.items()}
        for na in e.named_args():
            named[na.name] = self.ex(na.expr)
        return shape.emit(args, named)

    def print_call(self, e: ast.Call) -> str:
        parts = []
        for i, (a, t) in enumerate(zip(e.pos_args(), e.arg_types)):
            if i:
                parts.append('fputs(" ", stdout);')
            kind = ("array" if isinstance(t, TArray) else f"v{t.n}" if isinstance(t, TVec)
                    else {BOOL: "bool", STR: "str", COLOR: "color"}.get(t, "num"))
            parts.append(f"rt_print_{kind}({self.ex(a)});")
        parts.append("putchar('\\n');")
        return " ".join(parts)

    def if_stmt(self, s: ast.If, depth: int) -> List[str]:
        pad = "    " * depth
        out = [f"{pad}if ({self.ex(s.cond)}) {{"] + self.block(s.then_body, depth + 1)
        while s.else_body is not None:
            if len(s.else_body) == 1 and isinstance(s.else_body[0], ast.If):
                s = s.else_body[0]
                out += [f"{pad}}} else if ({self.ex(s.cond)}) {{"] + self.block(s.then_body, depth + 1)
                continue
            out += [f"{pad}}} else {{"] + self.block(s.else_body, depth + 1)
            break
        return out + [f"{pad}}}"]

    def for_stmt(self, s: ast.For, depth: int) -> List[str]:
        pad, inner = "    " * depth, "    " * (depth + 1)
        var = s.binding
        if s.is_range:
            lo, hi = (self.ex(a) for a in s.iterable.pos_args())
            i, end = self.fresh("i"), self.fresh("end")
            head = [f"{pad}for (float {i} = {lo}, {end} = {hi}; {i} < {end}; {i} += 1.0f) {{",
                    f"{inner}float {var.cname} = {i};"]
        else:
            arr, i, n = self.fresh("arr"), self.fresh("i"), self.fresh("n")
            et = ctype(var.typ)
            head = [f"{pad}{{",
                    f"{inner}rt_vec *{arr} = {self.ex(s.iterable)};",
                    f"{inner}for (int {i} = 0, {n} = {arr}->size; {i} < {n}; {i}++) {{",
                    f"{inner}    {et} {var.cname} = (({et} *){arr}->data)[{i}];"]
            return head + self.block(s.body, depth + 2) + [f"{inner}}}", f"{pad}}}"]
        return head + self.block(s.body, depth + 1) + [f"{pad}}}"]

    # -- program ---------------------------------------------------------
    def function(self, info) -> List[str]:
        b, fn = info.binding, info.decl
        params = ", ".join(f"{ctype(p.typ)} {p.cname}" for p in fn.param_bindings) or "void"
        head = f"static {ctype(b.ret)} {b.cname}({params})"
        body = self.block(fn.body, 1)
        if b.ret != VOID:
            body.append(f"    return {zero_value(b.ret)};")
        return [head + " {"] + body + ["}", ""]

    def global_init(self, item: ast.Let) -> List[str]:
        b = item.binding
        self.line = item.line
        value = self.ex(item.expr)
        if b.typ == STR:
            return [f"    {b.cname} = rt_strdup({value});"]
        if isinstance(b.typ, TArray):
            return ["    rt_persist = true;", f"    {b.cname} = {value};", "    rt_persist = false;"]
        return [f"    {b.cname} = {value};"]

    def program(self, video_output: Optional[str]) -> str:
        cfg = self.cfg
        render = cfg.mode == "render"
        out = ["/* Generated by the Lumina compiler. */",
               f"#define WIDTH  {cfg.width}",
               f"#define HEIGHT {cfg.height}",
               f"#define FPS    {cfg.fps}",
               f"#define RT_BACKGROUND {c_color(cfg.background)}",
               "#define RT_WIDTH()  " + ("WIDTH" if render else "GetScreenWidth()"),
               "#define RT_HEIGHT() " + ("HEIGHT" if render else "GetScreenHeight()")]
        with open(RUNTIME, encoding="utf-8") as f:
            out.append(f.read())

        out.append("/* globals */")
        for b in self.checked.globals:
            out.append(f"static {ctype(b.typ)} {b.cname};")
        fns = self.checked.fns
        if fns:
            out.append("\n/* functions */")
            for info in fns:
                b = info.binding
                params = ", ".join(f"{ctype(p.typ)} {p.cname}" for p in info.decl.param_bindings) or "void"
                out.append(f"static {ctype(b.ret)} {b.cname}({params});")
            out.append("")
            for info in fns:
                out.extend(self.function(info))

        setup, loops, events, timers = [], [], [], []
        for _, prog in self.checked.units:
            for item in prog.items:
                if isinstance(item, ast.Let):
                    setup += self.global_init(item)
                elif isinstance(item, ast.LoopBlock):
                    loops += self.block(item.body, 2)
                elif isinstance(item, ast.EventBlock):
                    self.line = item.line
                    events += [f"        if ({self.ex(item.trigger)}) {{"] + self.block(item.body, 3) + ["        }"]
                elif isinstance(item, ast.TimeBlock):
                    self.line = item.line
                    t = self.fresh("timer")
                    timers.append((t, self.ex(item.interval), self.block(item.body, 3)))
                elif isinstance(item, ast.FnDecl):
                    continue
                else:
                    setup += self.stmt(item, 1)

        out.append("int main(void) {")
        out.append("    SetTraceLogLevel(LOG_WARNING);")
        if render:
            out += ["    SetConfigFlags(FLAG_WINDOW_HIDDEN);",
                    f"    InitWindow(WIDTH, HEIGHT, {c_string(cfg.title)});",
                    WINDOW_CHECK,
                    "    RenderTexture2D rt_target = LoadRenderTexture(WIDTH, HEIGHT);",
                    f"    const int rt_frames = (int)(FPS * {c_float(cfg.duration)} + 0.5f);",
                    "    FILE *rt_pipe = popen(\"ffmpeg -y -loglevel error -f rawvideo -pixel_format rgba"
                    f" -video_size {cfg.width}x{cfg.height} -framerate {cfg.fps} -i pipe:0"
                    " -vf vflip -c:v libx264 -pix_fmt yuv420p -crf 18 "
                    + c_string('"' + (video_output or "output.mp4") + '"')[1:-1] + "\", \"w\");",
                    "    if (!rt_pipe) { fprintf(stderr, \"lumina: could not start ffmpeg\\n\"); return 1; }"]
        else:
            out += [f"    InitWindow(WIDTH, HEIGHT, {c_string(cfg.title)});", WINDOW_CHECK, "    SetTargetFPS(FPS);"]
        out += setup
        out.append("    rt_free_frame();")
        for t, _, _ in timers:
            out.append(f"    float {t} = 0.0f;")
        out.append("    long rt_frame = 0;")
        if render:
            out += ["    rt_dt = 1.0f / FPS;", "    for (; rt_frame < rt_frames; rt_frame++) {"]
        else:
            out += ["    for (; !WindowShouldClose(); rt_frame++) {"]
        out += ["#ifdef LUMINA_MAX_FRAMES",
                "        if (rt_frame >= LUMINA_MAX_FRAMES) break;",
                "#endif"]
        if not render:
            out.append("        rt_dt = GetFrameTime();")
        out.append("        rt_time += rt_dt;")
        out.append("        BeginTextureMode(rt_target);" if render else "        BeginDrawing();")
        out += events
        for t, interval, body in timers:
            out += [f"        {t} += rt_dt;",
                    f"        if ({interval} > 0.0f && {t} >= {interval}) {{",
                    f"            {t} -= {interval};"] + body + ["        }"]
        out += loops
        if render:
            out += ["        EndTextureMode();",
                    "        Image rt_img = LoadImageFromTexture(rt_target.texture);",
                    "        fwrite(rt_img.data, (size_t)WIDTH * HEIGHT * 4, 1, rt_pipe);",
                    "        UnloadImage(rt_img);",
                    "        if (rt_frame % FPS == 0) fprintf(stderr, \"\\rrendering %ld / %d frames\", rt_frame, rt_frames);"]
        else:
            out.append("        EndDrawing();")
        out += ["        rt_free_frame();", "    }"]
        if render:
            out += ["    fprintf(stderr, \"\\n\");",
                    "    if (pclose(rt_pipe) != 0) { fprintf(stderr, \"lumina: ffmpeg failed (is it installed?)\\n\"); return 1; }",
                    "    UnloadRenderTexture(rt_target);"]
        for b in self.checked.globals:
            if b.typ == TEXTURE:
                out.append(f"    UnloadTexture({b.cname});")
        out += ["    free(rt_arena);", "    CloseWindow();", "    return 0;", "}", ""]
        return "\n".join(out)


def gen_program(checked: Checked, video_output: Optional[str] = None) -> str:
    return Gen(checked).program(video_output)
