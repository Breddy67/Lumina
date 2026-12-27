"""Command-line entry point: `python -m lumina [build|run] file.lm`."""

import argparse
import os
import shlex
import subprocess
import sys

if not __package__:  # allow `python lumina/main.py ...` as well as `python -m lumina ...`
    sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    __package__ = "lumina"

from . import checker, codegen, parser, tokeniser  # noqa: E402
from .errors import LuminaError  # noqa: E402
from .lumina_ast import pp_program  # noqa: E402


def raylib_dir() -> str:
    """Raylib lives in $LUMINA_RAYLIB, or ~/.lumen/raylib by default."""
    if os.environ.get("LUMINA_RAYLIB"):
        return os.environ["LUMINA_RAYLIB"]
    return os.path.join(os.path.expanduser("~"), ".lumen", "raylib")


def compile_cmd(c_file: str, exe: str) -> list:
    root = raylib_dir()
    cmd = ["gcc", "-O2", c_file, "-o", exe, "-I" + os.path.join(root, "include"),
           os.path.join(root, "lib", "libraylib.a")]
    extra = os.environ.get("LUMINA_CFLAGS")
    if extra:
        cmd[1:1] = shlex.split(extra)
    if sys.platform in ("win32", "cygwin"):
        return cmd + ["-lopengl32", "-lgdi32", "-lwinmm"]
    if sys.platform == "darwin":
        return cmd + ["-framework", "CoreVideo", "-framework", "IOKit", "-framework", "Cocoa",
                      "-framework", "GLUT", "-framework", "OpenGL"]
    return cmd + ["-lGL", "-lm", "-lpthread", "-ldl", "-lrt", "-lX11"]


def compile_source(path: str, debug: bool = False, video_output=None):
    """Compile a .lm file to (C source, config). Exits with status 1 on any error."""
    try:
        with open(path, encoding="utf-8") as f:
            tokens = tokeniser.tokenise(f.read())
        prog = parser.parse(tokens)
    except OSError as e:
        sys.exit(f"Error: can't read {path}: {e.strerror}")
    except LuminaError as e:
        print(e.pp(), file=sys.stderr)
        sys.exit(1)

    if debug:
        print("Tokens:")
        print("\n".join(tokeniser.print_token(t) for t in tokens))
        print("AST:")
        print(pp_program(prog))

    try:
        diags, checked = checker.check(prog, os.path.dirname(os.path.abspath(path)))
    except LuminaError as e:
        print(e.pp(), file=sys.stderr)
        sys.exit(1)
    checker.print_diagnostics(diags)
    if any(d.severity == checker.Severity.ERROR for d in diags):
        sys.exit(1)
    if video_output and checked.config.mode != "render":
        sys.exit("Error: -o only applies to programs with mode = render in their config")
    if video_output and '"' in video_output:
        sys.exit("Error: the -o path can't contain a double quote")
    return codegen.gen_program(checked, video_output), checked.config


def build(path: str, debug: bool, video_output):
    base = os.path.splitext(os.path.basename(path))[0]
    c_file = base + ".c"
    exe = base + (".exe" if os.name == "nt" else "")
    print("=> Compiling Lumina source...")
    code, cfg = compile_source(path, debug, video_output)
    with open(c_file, "w", encoding="utf-8") as f:
        f.write(code)
    print(f"=> Building executable ({exe})...")
    try:
        result = subprocess.run(compile_cmd(c_file, exe))
    except FileNotFoundError:
        sys.exit("Error: gcc was not found on PATH")
    if result.returncode != 0:
        print(f"Error: GCC failed with exit code {result.returncode}"
              f" (is raylib installed in {raylib_dir()}?)", file=sys.stderr)
        sys.exit(1)
    return exe, cfg


def main() -> None:
    ap = argparse.ArgumentParser(prog="lumina", description="Lumina graphics scripting language")
    ap.add_argument("-d", "--debug", action="store_true", help="print tokens and AST")
    ap.add_argument("-o", "--output", help="video file to write (mode = render only)")
    sub = ap.add_subparsers(dest="command", required=True)
    for name, help_text in (("build", "compile a Lumina file"), ("run", "compile and run a Lumina file")):
        sub.add_parser(name, help=help_text).add_argument("file", help="the .lm source file")
    args = ap.parse_args()

    exe, cfg = build(args.file, args.debug, args.output)
    if args.command == "build":
        print("=> Build successful.")
        return
    print(f"=> Running {exe}...")
    code = subprocess.run([os.path.abspath(exe)]).returncode
    if code == 0 and cfg.mode == "render":
        print(f"Output written to {args.output or 'output.mp4'}")
    sys.exit(code)


if __name__ == "__main__":
    main()
