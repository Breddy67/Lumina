"""Built-in functions, variables and shapes, with their types and C code."""

from dataclasses import dataclass
from typing import Callable, Dict, List, Tuple

from .lumina_types import (BOOL, COLOR, NUM, STR, TEXTURE, VEC2, VEC3, VOID,
                           TArray, Typ)

Emit = Callable[[List[str], List[Typ]], str]


@dataclass
class Builtin:
    name: str
    sigs: List[Tuple[List[Typ], Typ]]  # accepted (parameter types, return type) pairs
    emit: Emit
    doc: str = ""


def _vec(prefix: str) -> Emit:
    """Pick the raymath Vector2*/Vector3* function by the first argument's type."""
    def emit(a: List[str], t: List[Typ]) -> str:
        return f"Vector{getattr(t[0], 'n', 2)}{prefix}({', '.join(a)})"
    return emit


def _c(fmt: str) -> Emit:
    return lambda a, t: fmt.format(*a)


def _math1(name: str, cfn: str) -> Builtin:
    return Builtin(name, [([NUM], NUM)], _c(cfn + "({0})"))


def _random(a: List[str], t: List[Typ]) -> str:
    if not a:
        return "rt_random01()"
    if len(a) == 1:
        return f"(float)GetRandomValue(0, (int)({a[0]}))"
    return f"(float)GetRandomValue((int)({a[0]}), (int)({a[1]}))"


def _push(a: List[str], t: List[Typ]) -> str:
    elem = t[0].elem if isinstance(t[0], TArray) else NUM
    suffix = {NUM: "f", VEC2: "v2", VEC3: "v3"}.get(elem, "f")
    return f"rt_push_{suffix}({a[0]}, {a[1]})"


def _clear(a: List[str], t: List[Typ]) -> str:
    return f"ClearBackground({a[0]})" if a else "ClearBackground(RT_BACKGROUND)"


def _key(fn: str) -> Builtin:
    return Builtin(fn, [([STR], BOOL)], _c(f"{''.join(w.capitalize() for w in fn.split('_'))}(rt_key({{0}}))"))


VEC_ARGS = [VEC2, VEC3]

BUILTINS: Dict[str, Builtin] = {b.name: b for b in [
    *[_math1(n, c) for n, c in [("sin", "sinf"), ("cos", "cosf"), ("tan", "tanf"), ("asin", "asinf"),
                                ("acos", "acosf"), ("atan", "atanf"), ("sqrt", "sqrtf"), ("abs", "fabsf"),
                                ("floor", "floorf"), ("ceil", "ceilf"), ("round", "roundf")]],
    Builtin("atan2", [([NUM, NUM], NUM)], _c("atan2f({0}, {1})")),
    Builtin("pow", [([NUM, NUM], NUM)], _c("powf({0}, {1})")),
    Builtin("min", [([NUM, NUM], NUM)], _c("fminf({0}, {1})")),
    Builtin("max", [([NUM, NUM], NUM)], _c("fmaxf({0}, {1})")),
    Builtin("clamp", [([NUM, NUM, NUM], NUM)], _c("Clamp({0}, {1}, {2})")),
    Builtin("lerp", [([NUM, NUM, NUM], NUM)], _c("Lerp({0}, {1}, {2})")),
    Builtin("map", [([NUM] * 5, NUM)], _c("Remap({0}, {1}, {2}, {3}, {4})")),
    Builtin("random", [([], NUM), ([NUM], NUM), ([NUM, NUM], NUM)], _random),
    Builtin("noise", [([NUM], NUM)], _c("rt_noise2({0}, 0.0f)")),
    Builtin("noise2", [([NUM, NUM], NUM)], _c("rt_noise2({0}, {1})")),
    Builtin("range", [([NUM, NUM], TArray(NUM))], _c("rt_range({0}, {1})")),
    Builtin("length", [([v], NUM) for v in VEC_ARGS], _vec("Length")),
    Builtin("distance", [([v, v], NUM) for v in VEC_ARGS], _vec("Distance")),
    Builtin("normalize", [([v], v) for v in VEC_ARGS], _vec("Normalize")),
    Builtin("dot", [([v, v], NUM) for v in VEC_ARGS], _vec("DotProduct")),
    Builtin("angle", [([v, v], NUM) for v in VEC_ARGS], _vec("Angle")),
    _key("is_key_pressed"), _key("is_key_down"), _key("is_key_released"), _key("is_key_up"),
    Builtin("get_char_pressed", [([], NUM)], _c("(float)GetCharPressed()")),
    Builtin("mouse_clicked", [([], BOOL)], _c("IsMouseButtonPressed(MOUSE_BUTTON_LEFT)")),
    Builtin("mouse_down", [([], BOOL)], _c("IsMouseButtonDown(MOUSE_BUTTON_LEFT)")),
    Builtin("mouse_released", [([], BOOL)], _c("IsMouseButtonReleased(MOUSE_BUTTON_LEFT)")),
    Builtin("is_mouse_button_pressed", [([NUM], BOOL)], _c("IsMouseButtonPressed((int)({0}))")),
    Builtin("is_mouse_button_down", [([NUM], BOOL)], _c("IsMouseButtonDown((int)({0}))")),
    Builtin("is_mouse_button_released", [([NUM], BOOL)], _c("IsMouseButtonReleased((int)({0}))")),
    Builtin("get_mouse_x", [([], NUM)], _c("(float)GetMouseX()")),
    Builtin("get_mouse_y", [([], NUM)], _c("(float)GetMouseY()")),
    Builtin("get_mouse_position", [([], VEC2)], _c("GetMousePosition()")),
    Builtin("get_mouse_wheel", [([], NUM)], _c("GetMouseWheelMove()")),
    Builtin("get_fps", [([], NUM)], _c("(float)GetFPS()")),
    Builtin("get_screen_width", [([], NUM)], _c("(float)GetScreenWidth()")),
    Builtin("get_screen_height", [([], NUM)], _c("(float)GetScreenHeight()")),
    Builtin("clear", [([], VOID), ([COLOR], VOID)], _clear),
    Builtin("str", [([NUM], STR)], _c("rt_str({0})")),
    Builtin("push", [([TArray(e), e], VOID) for e in (NUM, VEC2, VEC3)], _push),
    Builtin("load_texture", [([STR], TEXTURE)], _c("rt_load_texture({0})")),
    # print(...) takes any number of printable values; checker and codegen handle it.
    Builtin("print", [], lambda a, t: ""),
]}

# name -> (C expression, type)
VARIABLES: Dict[str, Tuple[str, Typ]] = {
    "pi": ("PI", NUM),
    "tau": ("(2.0f * PI)", NUM),
    "time": ("rt_time", NUM),
    "dt": ("rt_dt", NUM),
    "mouse": ("GetMousePosition()", VEC2),
    "width": ("(float)RT_WIDTH()", NUM),
    "height": ("(float)RT_HEIGHT()", NUM),
    "MOUSE_LEFT": ("(float)MOUSE_BUTTON_LEFT", NUM),
    "MOUSE_RIGHT": ("(float)MOUSE_BUTTON_RIGHT", NUM),
    "MOUSE_MIDDLE": ("(float)MOUSE_BUTTON_MIDDLE", NUM),
}


@dataclass
class Shape:
    params: List[Typ]
    named: Dict[str, Tuple[Typ, str]]  # name -> (type, default C value)
    emit: Callable[[List[str], Dict[str, str]], str]


def _named(**extra: Tuple[Typ, str]) -> Dict[str, Tuple[Typ, str]]:
    return {"color": (COLOR, "WHITE"), **extra}


SHAPES: Dict[str, Shape] = {
    "Circle": Shape([VEC2, NUM], _named(), lambda a, n: f"DrawCircleV({a[0]}, {a[1]}, {n['color']})"),
    "Rect": Shape([VEC2, NUM, NUM], _named(),
                  lambda a, n: f"DrawRectangleV({a[0]}, (Vector2){{ {a[1]}, {a[2]} }}, {n['color']})"),
    "Line": Shape([VEC2, VEC2], _named(thickness=(NUM, "1.0f")),
                  lambda a, n: f"DrawLineEx({a[0]}, {a[1]}, {n['thickness']}, {n['color']})"),
    "Triangle": Shape([VEC2, VEC2, VEC2], _named(),
                      lambda a, n: f"rt_triangle({a[0]}, {a[1]}, {a[2]}, {n['color']})"),
    "Arc": Shape([VEC2, NUM, NUM, NUM], _named(),
                 lambda a, n: f"DrawCircleSector({a[0]}, {a[1]}, {a[2]}, {a[3]}, 36, {n['color']})"),
    "Text": Shape([STR, VEC2], _named(size=(NUM, "20.0f")),
                  lambda a, n: f"rt_text({a[0]}, {a[1]}, {n['size']}, {n['color']})"),
    "Pixel": Shape([VEC2], _named(), lambda a, n: f"DrawPixelV({a[0]}, {n['color']})"),
    "Sprite": Shape([TEXTURE, VEC2], _named(scale=(NUM, "1.0f"), rotation=(NUM, "0.0f")),
                    lambda a, n: f"DrawTextureEx({a[0]}, {a[1]}, {n['rotation']}, {n['scale']}, {n['color']})"),
}

KEY_NAMES = (["space", "enter", "escape", "tab", "backspace", "left", "right", "up", "down",
              "shift", "control", "alt"] + [chr(c) for c in range(ord("a"), ord("z") + 1)]
             + [str(d) for d in range(10)])
