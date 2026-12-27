# Lumina

A small scripting language for real-time graphics and animations. A Lumina
program (`.lm`) is type-checked and compiled to a single C file that uses
[raylib](https://www.raylib.com/), then built with GCC into a native binary.

```
.lm source → Tokeniser → Parser → Type checker → C codegen → GCC + raylib → binary
```

You describe shapes, motion and events; Lumina writes the window, the frame
loop and the C.

---

## Installation

You need Python 3.9+, GCC, and raylib 5.0 built as a static library.

```
~/.lumen/raylib/include/   raylib.h, raymath.h
~/.lumen/raylib/lib/       libraylib.a
```

Get raylib from its [releases page](https://github.com/raysan5/raylib/releases/tag/5.0)
(on Windows the `win64_mingw-w64` zip already has `libraylib.a`; on Linux and macOS build it
from source with `make` in `src/`). To keep it somewhere else, set `LUMINA_RAYLIB` to the
folder that holds `include/` and `lib/`.

Lumina has no Python dependencies. Optionally `pip install -e .` adds a `lumina` command.

## Usage

```bash
python -m lumina run Examples/Bouncing_Ball.lm     # compile and run
python -m lumina build Examples/Bouncing_Ball.lm   # writes Bouncing_Ball.c and the binary
python -m lumina -d build scene.lm                 # also print tokens and the AST
python -m lumina -o clip.mp4 run scene.lm          # render-mode program to a video
```

`python lumina/main.py ...` works the same way. Output files go to the current folder.
Extra GCC flags can be passed in `LUMINA_CFLAGS`.

---

## Language reference

Newlines don't matter, `//` starts a comment.

### Config block

Optional, at the top of the file:

```
config {
  width      = 800        // default 800
  height     = 600        // default 600
  fps        = 60         // default 60
  title      = "My Scene"
  background = #0f0f19    // colour used by clear()
  mode       = interactive  // or render
  duration   = 10s        // required when mode = render
}
```

### Types

| Type | Example |
|------|---------|
| `Num` | `3`, `0.5` (C `float`) |
| `Bool` | `true`, `false` |
| `Str` | `"hello"` (escapes: `\"` `\\` `\n` `\t`) |
| `Color` | `#ff0000`, `#ff000080` |
| `Vec2` | `(100, 200)` — fields `.x .y` |
| `Vec3` | `(1, 2, 3)` — fields `.x .y .z` |
| `[T]` | `[1, 2, 3]`, `[(0, 0), (1, 1)]` — arrays of `Num`, `Vec2` or `Vec3` |

Time literals are numbers in seconds: `1s` is `1`, `500ms` is `0.5`.

### Variables

```
let x = 10
let pos: Vec2 = (100, 200)
let pts: [Vec2] = []
x += 1
pos.y -= 5
pts[0] = (3, 4)
```

Types are inferred; an annotation is checked against the value. Top-level `let`s are
globals that functions and every block can use.

### Operators

`+ - * /` on numbers; `+ -` between vectors of the same size, `vector * number`,
`number * vector`, `vector / number`, unary `-`. Comparisons `< > <= >=` on numbers,
`== !=` on any type except arrays, and `and`, `or`, `not` (or `!`) on Bools.

### Control flow

```
if (x > 0) {
  // ...
} else if (x == 0) {
  // ...
} else {
  // ...
}

for item in my_array { }      // item is a copy of each element
for i in range(0, 10) { }     // 0, 1, ..., 9
```

### Functions

```
fn dist(a: Vec2, b: Vec2) {
  let d = a - b
  return sqrt(d.x * d.x + d.y * d.y)
}
```

Unannotated parameters are `Num`. The return type is inferred from the `return`
statements (a function without `return value` returns nothing). Functions can call each
other in any order and recurse. They can't return arrays or textures.

### Drawing

`draw` takes a shape; named options come after the positional arguments.

```
draw Circle((x, y), radius, color=#ff0000)
draw Rect((x, y), width, height, color=#00ff00)
draw Line((x1, y1), (x2, y2), color=#ffffff, thickness=2)
draw Triangle((x1, y1), (x2, y2), (x3, y3), color=#0000ff)   // any vertex order
draw Arc((x, y), radius, start_deg, end_deg, color=#ff00ff)  // a filled pie slice
draw Text("hello", (x, y), color=#ffffff, size=24)
draw Pixel((x, y), color=#ff0000)
draw Sprite(texture, (x, y), scale=1, rotation=0, color=#ffffff)
```

`color` defaults to white. Textures load once, in a top-level let:
`let player = load_texture("player.png")`.

### Execution blocks

```
loop { }                  // every frame (several loop blocks run in order)
on mouse_clicked() { }    // every frame where the condition is true
every 500ms { }           // each time the interval passes
```

Each frame runs the `on` blocks, then the `every` blocks, then the `loop` blocks, all
between raylib's `BeginDrawing` and `EndDrawing`. Top-level statements outside blocks run
once at start-up.

### Built-in variables

| Name | Type | Meaning |
|------|------|---------|
| `time` | `Num` | seconds since start |
| `dt` | `Num` | seconds since the last frame |
| `mouse` | `Vec2` | mouse position |
| `width`, `height` | `Num` | window size |
| `pi`, `tau` | `Num` | π, 2π |
| `MOUSE_LEFT`, `MOUSE_RIGHT`, `MOUSE_MIDDLE` | `Num` | button numbers |

### Built-in functions

| Group | Functions |
|-------|-----------|
| Math | `sin cos tan asin acos atan atan2 sqrt pow abs floor ceil round min max`, `clamp(v, lo, hi)`, `lerp(a, b, t)`, `map(v, in_lo, in_hi, out_lo, out_hi)` |
| Random / noise | `random()` → 0 ≤ n < 1; `random(max)` → whole number 0..max; `random(min, max)` → whole number min..max; `noise(x)`, `noise2(x, y)` → Perlin noise in about −1..1 |
| Vectors (Vec2 or Vec3) | `length(v) distance(a, b) normalize(v) dot(a, b) angle(a, b)` (radians) |
| Keyboard | `is_key_pressed(k) is_key_down(k) is_key_released(k) is_key_up(k)`, `get_char_pressed()`. Key names: `"space" "enter" "escape" "tab" "backspace" "left" "right" "up" "down" "shift" "control" "alt"`, `"a"`–`"z"`, `"0"`–`"9"` (any case) |
| Mouse | `mouse_clicked() mouse_down() mouse_released()` (left button), `is_mouse_button_pressed(b) is_mouse_button_down(b) is_mouse_button_released(b)`, `get_mouse_x() get_mouse_y() get_mouse_position() get_mouse_wheel()` |
| Arrays | `range(from, to)`, `push(array, value)` |
| Other | `clear()`, `clear(color)`, `print(...)` (any values, space-separated), `str(num)`, `get_fps() get_screen_width() get_screen_height()`, `load_texture(path)` |

### Imports

```
import geo from "geo.lm"     // path relative to this file

print(geo.unit, geo.scale((1, 2)))
```

A module may contain only `fn` and `let`. Its names are reached as `module.name`.

---

## Examples

`Examples/` has a bouncing ball (plain and vector versions), a fractal tree, Perlin noise
and noise terrain, a random walk and a shapes demo.

### Bouncing ball

```
config {
  width = 800
  height = 600
  title = "Bouncing Ball"
}

let pos = (20, height / 2)
let vel = (10, 6)
let r = 20

loop {
  clear()
  vel.y += 0.6
  pos += vel
  if (pos.y + r > height) { pos.y = height - r   vel.y = vel.y * -1 }
  if (pos.x + r > width) { pos.x = width - r   vel.x = vel.x * -1 }
  else if (pos.x - r < 0) { pos.x = r   vel.x = vel.x * -1 }
  draw Circle(pos, r, color=#00ff00)
}
```

### Fractal tree

```
config { width = 600 height = 600 title = "Fractal Tree" }

fn branch(pos: Vec2, ang, len, depth) {
  let rad = ang * (pi / 180)
  let tip = pos + (cos(rad), sin(rad)) * len
  draw Line(pos, tip)
  if (depth > 0) {
    branch(tip, ang - 20, len * 0.7, depth - 1)
    branch(tip, ang + 20, len * 0.7, depth - 1)
  }
}

loop {
  clear()
  branch((300, 580), -90, 120, 7)
}
```

---

## Render mode

With `mode = render` and a `duration`, the program draws off-screen at a fixed `dt` of
`1 / fps` and pipes the frames to `ffmpeg` (which must be on PATH) to make an H.264 video:

```bash
python -m lumina -o animation.mp4 run scene.lm   # default output.mp4
```

---

## Diagnostics

The checker reports every problem it finds before any C is written:

```
1 error(s), 1 warning(s)

[ERROR] line 2, function 'foo' — undefined variable 'bar'
[WARNING] line 1, top level — variable 'unused' is defined but never used
```

Errors stop the build; warnings don't. Indexing outside an array stops the running
program with the array size and line number.

---

## Compiler architecture

| Module | Role |
|--------|------|
| `tokeniser.py` | source → tokens |
| `parser.py` | recursive-descent parser → AST (`lumina_ast.py`) |
| `checker.py` | scoped type checker; infers types, resolves names, emits diagnostics |
| `codegen.py` | typed AST → C |
| `runtime.c` | C helpers pasted into every program (arrays, strings, noise, input) |
| `predefined.py` | built-in functions, variables and shapes with their types and C code |
| `lumina_types.py` | the type system |
| `main.py` | command line (`build` / `run`) |

Memory: arrays and `str()` results created during a frame are freed when the frame ends;
arrays in top-level `let`s live for the whole program, and top-level `Str` variables keep
their own copy.

## Tests

```bash
python tests/run_tests.py
```

Each `tests/cases/*.lm` program is compiled, built with `gcc -Wall -Wextra -Werror` under
AddressSanitizer and UndefinedBehaviorSanitizer against `tests/raylib_stub.c` (a fake raylib
that prints every draw call and replays scripted input), run for four frames, and compared
with its `.out` file. `tests/errors/*.lm` must fail with the expected diagnostic, and every
example must build and run cleanly. `--update` rewrites the `.out` files. The tests need
only the raylib headers, and GitHub Actions runs them on every push (Python 3.9 and 3.13).

## Known limitations

- Arrays can't be reassigned or returned from functions; change them with `push` and indexing.
- A string made by `str()` inside a frame lasts until the end of that frame unless it is
  stored in a top-level `Str` variable.
- Drawing from an `on` or `every` block happens before the `loop` blocks, so a `clear()`
  in `loop` wipes it.
- No user-defined structs, no `while`, no `break`.

## License

MIT
