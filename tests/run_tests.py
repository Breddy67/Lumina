"""Lumina test suite.

    python tests/run_tests.py            # run everything
    python tests/run_tests.py --update   # rewrite the golden .out files

* tests/cases/*.lm   compile, build with gcc -Wall -Wextra -Werror under ASan/UBSan
                     against tests/raylib_stub.c, run, and compare stdout with the .out file.
* tests/errors/*.lm  must fail to compile; the first line `// expect: text` must appear
                     in the diagnostics.
* Examples/*.lm      must compile and run cleanly against the stub (no golden output).

Needs gcc and the raylib headers (in $LUMINA_RAYLIB/include or ~/.lumen/raylib/include).
"""

import io
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import redirect_stdout

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from lumina import checker, codegen, parser, tokeniser  # noqa: E402
from lumina.errors import LuminaError  # noqa: E402
from lumina.main import raylib_dir  # noqa: E402

TESTS = os.path.join(ROOT, "tests")
CFLAGS = ["-std=gnu99", "-g", "-Wall", "-Wextra", "-Werror",
          "-fsanitize=address,undefined", "-fno-sanitize-recover=all"]


def compile_lm(path: str):
    """Return (C code or None, diagnostics text)."""
    out = io.StringIO()
    try:
        with open(path, encoding="utf-8") as f:
            prog = parser.parse(tokeniser.tokenise(f.read()))
        diags, checked = checker.check(prog, os.path.dirname(path))
    except LuminaError as e:
        return None, e.pp()
    with redirect_stdout(out):
        checker.print_diagnostics(diags)
    if any(d.severity == checker.Severity.ERROR for d in diags):
        return None, out.getvalue()
    return codegen.gen_program(checked, "out.mp4"), out.getvalue()


def build_and_run(path: str, workdir: str, stub_obj: str):
    code, diags = compile_lm(path)
    if code is None:
        return False, "compile failed:\n" + diags
    name = os.path.splitext(os.path.basename(path))[0]
    c_file = os.path.join(workdir, name + ".c")
    exe = os.path.join(workdir, name)
    with open(c_file, "w", encoding="utf-8") as f:
        f.write(code)
    inc = "-I" + os.path.join(raylib_dir(), "include")
    r = subprocess.run(["gcc", *CFLAGS, inc, c_file, stub_obj, "-o", exe, "-lm"],
                       capture_output=True, text=True)
    if r.returncode != 0:
        return False, "gcc failed:\n" + r.stderr
    env = dict(os.environ, LUMINA_STUB_FRAMES="4", ASAN_OPTIONS="detect_leaks=1")
    r = subprocess.run([exe], capture_output=True, text=True, cwd=workdir, env=env, timeout=60)
    if r.returncode != 0:
        return False, f"exit code {r.returncode}:\n{r.stderr[-3000:]}"
    return True, diags + r.stdout


def main() -> int:
    update = "--update" in sys.argv
    failures = []
    passed = 0
    with tempfile.TemporaryDirectory() as work:
        stub_obj = os.path.join(work, "raylib_stub.o")
        inc = "-I" + os.path.join(raylib_dir(), "include")
        r = subprocess.run(["gcc", *CFLAGS, inc, "-c", os.path.join(TESTS, "raylib_stub.c"), "-o", stub_obj],
                           capture_output=True, text=True)
        if r.returncode != 0:
            print("could not build the raylib stub (are the raylib headers installed?)\n" + r.stderr)
            return 1
        for d in ("cases", "errors"):
            for f in sorted(os.listdir(os.path.join(TESTS, d))):
                path = os.path.join(TESTS, d, f)
                if not f.endswith(".lm") or f.startswith("_"):
                    continue
                first = open(path, encoding="utf-8").readline()
                if "needs: ffmpeg" in first and shutil.which("ffmpeg") is None:
                    print(f"SKIP {d}/{f} (ffmpeg not found)")
                    continue
                if d == "cases":
                    ok, output = build_and_run(path, work, stub_obj)
                    golden = path[:-3] + ".out"
                    if ok and update:
                        with open(golden, "w", encoding="utf-8") as g:
                            g.write(output)
                    elif ok:
                        expected = open(golden, encoding="utf-8").read() if os.path.exists(golden) else None
                        if expected != output:
                            ok, output = False, f"output differs from {os.path.basename(golden)}:\n{output}"
                else:
                    want = first.split("expect:", 1)[1].strip() if "expect:" in first else "?"
                    code, diags = compile_lm(path)
                    ok = code is None and want in diags
                    output = f"expected an error containing {want!r}, got:\n{diags}"
                label = f"{d}/{f}"
                if ok:
                    passed += 1
                    print(f"PASS {label}")
                else:
                    failures.append(label)
                    print(f"FAIL {label}\n{output}")
        for f in sorted(os.listdir(os.path.join(ROOT, "Examples"))):
            if f.endswith(".lm"):
                ok, output = build_and_run(os.path.join(ROOT, "Examples", f), work, stub_obj)
                ok = ok and "warning(s)" not in output
                label = f"Examples/{f}"
                if ok:
                    passed += 1
                    print(f"PASS {label}")
                else:
                    failures.append(label)
                    print(f"FAIL {label}\n{output}")
    print(f"\n{passed} passed, {len(failures)} failed")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
