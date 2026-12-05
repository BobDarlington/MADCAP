#!/usr/bin/env python3
"""Verify the 2-D formula front end (formula map -> division reduction ->
script analysis) and the full 2-D -> linear -> interpreter path."""
import io
import madcap
import frontend


def check(name, got, expected):
    ok = got == expected
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        print(f"   expected: {expected!r}")
        print(f"   got:      {got!r}")
    return ok

all_ok = True

# the three documented grids linearize as expected
for title, grid, arrays, expect in frontend.EXAMPLES:
    if expect is None:
        continue
    all_ok &= check(title, frontend.linearize(grid, arrays), expect)

# end to end: the page-33 formula, linearized, runs in the interpreter
grid = frontend.EXAMPLES[0][1]
linear = frontend.linearize(grid, {"A"})
prog = (
    "subscript range A_0 to 10\n"
    "R = 5.0\nA_3 = 2.0\na = 1.5\ni = 3\n"
    f"{linear}\n"
    'print by "+xxx.xxxxx": phi\nstop 0\n'
)
buf = io.StringIO()
madcap.run_source(prog, "", out=buf)
# (5^2 - 1)/A_3 + 3a = 24/2 + 4.5 = 16.5
all_ok &= check("end-to-end value", buf.getvalue().strip(), "+ 16.50000")

# integrated path: a 2-D displayed formula entered as a {{{ }}} block inside
# an ordinary program, expanded automatically by madcap.run_source
prog2d = (
    "subscript range A_0 to 10\n"
    "R = 5.0\nA_3 = 2.0\na = 1.5\ni = 3\n"
    "{{{\n"
    "          2\n"
    "         R - 1\n"
    "phi =    _______    + 3a\n"
    "         A\n"
    "          i\n"
    "}}}\n"
    'print by "+xxx.xxxxx": phi\nstop 0\n'
)
buf = io.StringIO()
madcap.run_source(prog2d, "", out=buf)
all_ok &= check("inline {{{ }}} block via interpreter", buf.getvalue().strip(), "+ 16.50000")

# adjacency of scripts: two superscripted terms separated by an operator must
# each keep their own exponent. A script sits directly against its base, so the
# '+' (blank above it) must NOT steal the second term's superscript.
two_sup = "\n".join([
    "       2     2",
    "r = dxm + dym",
])
all_ok &= check("adjacent superscripts (no operator theft)",
                frontend.linearize(two_sup), "r = dxm^2 + dym^2")

print("\nALL PASS" if all_ok else "\nSOME FAILED")
import sys
sys.exit(0 if all_ok else 1)
