#!/usr/bin/env python3
"""Verify the interpreter produces the mathematically-correct output."""
import io, sys, math
import madcap

def run(path, inp=""):
    buf = io.StringIO()
    src = open(path).read()
    madcap.run_source(src, inp, out=buf)
    return buf.getvalue()

def check(name, got, expected):
    ok = got == expected
    print(f"[{'PASS' if ok else 'FAIL'}] {name}")
    if not ok:
        print(f"   expected: {expected!r}")
        print(f"   got:      {got!r}")
    return ok

all_ok = True

# ex1: sums of 1+2+3=6 and 10.5+0.25+0.25+1.0=12
out = run("examples/ex1_sum.mad", "3 1.0 2.0 3.0  4 10.5 0.25 0.25 1.0")
all_ok &= check("ex1 array sum", out, "sum = + 6.00000\nsum = +12.00000\n")

# ex2: 5! = 120
out = run("examples/ex2_factorial.mad", "5")
all_ok &= check("ex2 factorial", out, "5! = 120\n")
# extra: 7! = 5040
out = run("examples/ex2_factorial.mad", "7")
all_ok &= check("ex2 factorial(7)", out, "7! = 5040\n")

# ex3: Newton sqrt(2); check the printed value matches math.sqrt(2) to 6 dp
out = run("examples/ex3_newton.mad").strip()
val = float(out)
all_ok &= check("ex3 newton sqrt(2) within 1e-6", abs(val - math.sqrt(2)) < 1e-6, True)

# ex4: union + membership
out = run("examples/ex4_sets.mad")
all_ok &= check("ex4 word-sets", out, "4 is present\n{0, 2, 3, 4, 5, 7}\n")

# ex7: Wells (p.35) sum of squares -> y = 100.0
out = run("examples/ex7_sum_of_squares.mad")
all_ok &= check("ex7 sum of squares", out.strip(), "y = +100.0")

# ex6: Figure 1 (page 35) partition program, corrected (P_0=1 + sign).
# Exercises the comma-list `for`, unbounded `for k`, `loop back` inside an
# `if`, `go to` into a nested label, `->` assignment, and named formats.
out = run("examples/ex6_fig1_partitions.mad")
import re as _re
nums = [int(_re.findall(r"-?\d+", line)[-1]) for line in out.strip().splitlines()]
known = [1, 2, 3, 5, 7, 11, 15, 22, 30, 42, 56, 77, 101, 135, 176]
all_ok &= check("ex6 Fig-1 partitions p(1..15)", nums, known)

# Appendix I: the 1966 flagship program ("Calculation of Z*-factor
# coefficients") runs end-to-end on chosen test input. The exact values are a
# reproducibility guard (deterministic for this data and the ipt(j/2) reading
# of the manual's entier bracket), NOT a historical validation -- the paper
# prints no sample run. See examples/appendixI_run.mad and CORPUS.md item 4.
out = run("examples/appendixI_run.mad", open("examples/appendixI_run.in").read())
rows = out.strip().splitlines()
all_ok &= check("appI runs: 70 Z* lines", len(rows), 70)
all_ok &= check("appI first line", rows[0], "Zstar(1,1) = +    1101.160")
all_ok &= check("appI last line", rows[-1], "Zstar(10,7) = +       0.785")

# eos_montecarlo: the Metropolis Monte Carlo equation-of-state example. An
# invented MADCAP program (not historical) that runs the 1953 method on a
# scaled-down 16-disk system with the paper's middle-square RNG, using 2-D
# displayed formulae. Deterministic (fixed seed), so the output is a
# reproducibility guard, not a physical reproduction of the paper's Table I.
out = run("examples/eos_montecarlo.mad").strip().splitlines()
all_ok &= check("eos runs: 5 report lines", len(out), 5)
all_ok &= check("eos acceptance line", out[1], "acceptance ratio     = +0.804")
all_ok &= check("eos pressure line", out[4], "PA/NkT  (illustrative) = + 2.593")

print()
print("ALL PASS" if all_ok else "SOME FAILED")
sys.exit(0 if all_ok else 1)
