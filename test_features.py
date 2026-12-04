#!/usr/bin/env python3
"""Lock-in tests for the Appendix I language features."""
import io
import madcap


def run(src):
    buf = io.StringIO()
    madcap.run_source(src, "", out=buf)
    return buf.getvalue().strip()


def check(name, got, expected):
    ok = got == expected
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        print(f"   expected: {expected!r}\n   got:      {got!r}")
    return ok

ok = True

ok &= check("pi constant", run("print: pi\nstop 0\n"), "3.141592654")

ok &= check("is even / otherwise", run(
    "b = 4\nif b is even\n  print: 100\notherwise\n  print: 200\n"
    "b = 7\nif b is even\n  print: 100\notherwise\n  print: 200\nstop 0\n"),
    "100\n200")

ok &= check("multi-statement if:", run(
    "a = 5\nc = 5\nif a = c: a+1 -> a, go to #9\nprint: 111\n#9 print: a\nstop 0\n"),
    "6")

ok &= check("sense lights", run(
    "turn on lights 3\nif sense 3 is on: print: 333\n"
    "if sense 2 is on: print: 222\nstop 0\n"),
    "333")

ok &= check("compound quantifier", run(
    "for i = 0, 1, ...; j = 0, 3, ...\n"
    "  if i > 2, exit from loop\n"
    '  print by "+D:+DD": i, j\nstop 0\n'),
    "+0:+ 0\n+1:+ 3\n+2:+ 6")

ok &= check("number-type cast + format variable", run(
    '(20 characters) Fmt = "v=+DDD"\nn = 42\nprint by Fmt: n\nstop 0\n'),
    "v=+ 42")

ok &= check("constant-array initializer", run(
    "subscript range: Constant_0 to 4: 21.16, 2.37*10^-2, pi, pi/4, 19\n"
    "print: Constant_0, Constant_4\nstop 0\n"),
    "21.16 19")

print("\nALL PASS" if ok else "\nSOME FAILED")
import sys
sys.exit(0 if ok else 1)
