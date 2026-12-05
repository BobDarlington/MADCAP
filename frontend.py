#!/usr/bin/env python3
r"""
frontend.py -- a prototype of MADCAP's two-dimensional formula front end.

Mark Wells's 1963 CACM paper ("MADCAP: A Scientific Compiler for a Displayed
Formula Textbook Language") describes how a displayed, two-dimensional formula
is turned into a one-line form in three steps:

    1. formula mapping  - build a 2-D map (a replica of the printed page)
    2. division reduction - parenthesize each numerator / denominator and
                            replace the underscore division-line with '/',
                            using the *length and covering* of the lines
    3. script analysis   - linearize super/subscripts with the internal
                            symbols 'exp' (exponent) and 'ind' (index)

This module implements that pipeline on a plain-text stand-in for the
Flexowriter page: a GRID of text lines where

    - a run of '_' is a displayed-division line (the underscore was used
      *exclusively* for this in real MADCAP; a reserved bit marked it),
    - a character one row ABOVE its base is a superscript,
    - a character one row BELOW its base is a subscript,
    - everything else sits on its own row/column as printed.

The output is linear MADCAP markup that madcap.py already understands
(`^` exponent, `_` index, `/` divide, `*` multiply). So:

        2-D grid  --frontend-->  linear markup  --madcap.py-->  value

Scope: this is a prototype that handles the paper's own examples (nested
displayed division with coefficients outside the "covering" span, numeric
exponents, array indices). It is not a complete Flexowriter front end --
see the notes at the bottom.
"""

import re
import sys

OPERAND_END = set("0123456789)]|") | set("abcdefghijklmnopqrstuvwxyz"
                                          "ABCDEFGHIJKLMNOPQRSTUVWXYZ")
OPERATOR_CHARS = set("+-=<>*/,")


# ---------------------------------------------------------------------------
# grid helpers
# ---------------------------------------------------------------------------
def char_at(lines, r, c):
    if 0 <= r < len(lines) and 0 <= c < len(lines[r]):
        return lines[r][c]
    return " "


def region_blank(lines, r0, r1, c0, c1):
    for r in range(r0, r1 + 1):
        for c in range(c0, c1 + 1):
            if char_at(lines, r, c) != " ":
                return False
    return True


def find_primary_bar(lines, r0, r1, c0, c1):
    """Longest run of '_' fully inside the window -> (row, col0, col1)."""
    best = None
    for r in range(r0, r1 + 1):
        c = c0
        while c <= c1:
            if char_at(lines, r, c) == "_":
                s = c
                while c <= c1 and char_at(lines, r, c) == "_":
                    c += 1
                length = c - s
                if length >= 2 and (best is None or length > best[3]):
                    best = (r, s, c - 1, length)
            else:
                c += 1
    if best:
        return best[0], best[1], best[2]
    return None


# ---------------------------------------------------------------------------
# joining with implied multiplication
# ---------------------------------------------------------------------------
def combine(a, b):
    """Join two linear fragments, inserting '*' for juxtaposition."""
    a, b = a.strip(), b.strip()
    if not a:
        return b
    if not b:
        return a
    la, fb = a[-1], b[0]
    if la in OPERATOR_CHARS or fb in OPERATOR_CHARS:
        return a + " " + b
    # operand followed by operand or '(' -> implied multiplication
    if (la in OPERAND_END) and (fb in OPERAND_END or fb == "("):
        return a + "*" + b
    return a + " " + b


def juxta_fix(s):
    """Insert '*' for digit|letter, digit|'(', ')'|operand juxtapositions."""
    s = re.sub(r"(\d)\s*([A-Za-z(])", r"\1*\2", s)
    s = re.sub(r"(\))\s*([A-Za-z0-9(])", r"\1*\2", s)
    return s


# ---------------------------------------------------------------------------
# step 3: script analysis on a region with no division bar
# ---------------------------------------------------------------------------
def base_row(lines, r0, r1, c0, c1):
    """The row carrying the most ink is the main line of this region."""
    best_r, best_n = r0, -1
    for r in range(r0, r1 + 1):
        n = sum(1 for c in range(c0, c1 + 1) if char_at(lines, r, c) != " ")
        if n > best_n:
            best_n, best_r = n, r
    return best_r


def linearize_region(lines, r0, r1, c0, c1, arrays):
    if region_blank(lines, r0, r1, c0, c1):
        return ""
    br = base_row(lines, r0, r1, c0, c1)
    # collect base-line tokens with their column, plus any scripts above/below
    out = []
    c = c0
    while c <= c1:
        ch = char_at(lines, br, c)
        if ch == " ":
            c += 1
            continue
        # read a maximal base token (name/number/operator/paren)
        start = c
        if ch.isalpha():
            while c <= c1 and char_at(lines, br, c).isalpha():
                c += 1
        elif ch.isdigit() or ch == ".":
            while c <= c1 and (char_at(lines, br, c).isdigit()
                               or char_at(lines, br, c) == "."):
                c += 1
        else:
            c += 1
        token = "".join(char_at(lines, br, k) for k in range(start, c)).strip()
        tok_c0, tok_c1 = start, c - 1

        # superscript: ink in rows above, columns from tok end rightward
        sup = collect_script(lines, r0, br - 1, tok_c1, c1)
        # subscript: ink in rows below
        sub = collect_script(lines, br + 1, r1, tok_c1, c1)

        token = apply_scripts(token, sup, sub, arrays)
        out.append(token)
        c = max(c, tok_c1 + 1)
        # skip columns consumed by the scripts so the next base token is clean
        if sup or sub:
            c = script_consumed_upto(lines, r0, r1, br, tok_c1, c1) + 1

    s = " ".join(t for t in out if t)
    return juxta_fix(s).strip()


def collect_script(lines, r0, r1, c_from, c1):
    """Characters in rows r0..r1 to the right of c_from (inclusive+1)."""
    if r0 > r1:
        return ""
    chars = []
    for c in range(c_from + 1, c1 + 1):
        got = ""
        for r in range(r0, r1 + 1):
            ch = char_at(lines, r, c)
            if ch != " ":
                got = ch
                break
        if got == "":
            break          # a blank column ends the script; scripts sit
                           # directly against their base (x2, not x  2), so a
                           # gap means this token has no script -- this stops an
                           # operator from stealing the next term's superscript
        chars.append(got)
    return "".join(chars).strip()


def script_consumed_upto(lines, r0, r1, br, c_from, c1):
    last = c_from
    for c in range(c_from + 1, c1 + 1):
        has = any(char_at(lines, r, c) != " " for r in range(r0, r1 + 1) if r != br)
        base = char_at(lines, br, c) != " "
        if has and not base:
            last = c
        elif not has:
            break
    return last


def apply_scripts(token, sup, sub, arrays):
    """Turn a base token + its scripts into linear markup."""
    result = token
    if sup:
        # numeric superscript -> exponent; symbolic after ')' -> exponent;
        # symbolic after a single letter -> name modifier (paper, p.34)
        if re.fullmatch(r"-?\d+", sup):
            result = f"{result}^{sup}"
        elif token and token[-1] in ")]":
            result = f"{result}^({sup})"
        elif len(token) == 1 and token.isalpha():
            result = f"{result}{sup}"            # modifier: part of the name
        else:
            result = f"{result}^({sup})"
    if sub:
        is_array = token in arrays
        if is_array:
            result = f"{result}_{sub}" if re.fullmatch(r"\w+", sub) else f"{result}_({sub})"
        else:
            result = f"{result}{sub}"             # modifier: part of the name
    return result


# ---------------------------------------------------------------------------
# step 2: division reduction (recursive; honors covering span)
# ---------------------------------------------------------------------------
def reduce(lines, r0, r1, c0, c1, arrays):
    if region_blank(lines, r0, r1, c0, c1):
        return ""
    bar = find_primary_bar(lines, r0, r1, c0, c1)
    if bar is None:
        return linearize_region(lines, r0, r1, c0, c1, arrays)
    br, bc0, bc1 = bar
    left = reduce(lines, r0, r1, c0, bc0 - 1, arrays)
    right = reduce(lines, r0, r1, bc1 + 1, c1, arrays)
    num = reduce(lines, r0, br - 1, bc0, bc1, arrays)
    den = reduce(lines, br + 1, r1, bc0, bc1, arrays)
    frac = f"({num})/({den})"
    res = frac
    if left:
        res = combine(left, res)
    if right:
        res = combine(res, right)
    return res


# ---------------------------------------------------------------------------
# public entry point
# ---------------------------------------------------------------------------
def linearize(grid, arrays=None):
    """grid: a multi-line string (the 2-D map). Returns linear MADCAP markup."""
    if arrays is None:
        arrays = set()
    lines = grid.split("\n")
    width = max((len(l) for l in lines), default=0)
    r1 = len(lines) - 1
    return reduce(lines, 0, r1, 0, width - 1, arrays).strip()


# ---------------------------------------------------------------------------
# demo / self-test
# ---------------------------------------------------------------------------
EXAMPLES = []

# 1) the page-33 example:  phi = (R^2 - 1)/A_i + 3a
EXAMPLES.append((
    "phi (page 33 two-dimensional map)",
    "\n".join([
        "          2",
        "         R - 1",
        "phi =    _______    + 3a",
        "         A",
        "          i",
    ]),
    {"A"},                         # A is an array name -> subscript is an index
    "phi = (R^2 - 1)/(A_i) + 3*a",
))

# 2) covering: a sits OUTSIDE the bar span -> coefficient  a(B+C)/D
EXAMPLES.append((
    "coefficient outside the covering span",
    "\n".join([
        "      B + C",
        "A = a _____",
        "        D",
    ]),
    set(),
    "A = a*(B + C)/(D)",
))

# 3) nested displayed division:  A = (B/(C+D) - E)/F
#    NB: the outer bar must *cover* the whole numerator, including "- E"
#    (the paper: "length and covering of the division lines determine
#    interpretation"). A too-short bar changes the meaning on purpose.
EXAMPLES.append((
    "nested displayed division",
    "\n".join([
        "        B",
        "      _______",
        "      C + D    - E",
        "A =   ______________",
        "          F",
    ]),
    set(),
    "A = ((B)/(C + D) - E)/(F)",
))


def _run_demo():
    import importlib
    md = importlib.import_module("madcap")
    print("=" * 70)
    for title, grid, arrays, expect in EXAMPLES:
        print(f"\n## {title}\n")
        print(grid)
        got = linearize(grid, arrays)
        print(f"\n  linearized ->  {got}")
        if expect is not None:
            print(f"  expected   ->  {expect}")
            print(f"  {'MATCH' if got == expect else 'DIFF'}")
    # run the page-33 formula through the interpreter end to end
    print("\n" + "=" * 70)
    print("End-to-end: 2-D formula -> linear -> interpreter\n")
    grid = EXAMPLES[0][1]
    linear = linearize(grid, {"A"})
    prog = (
        'subscript range A_0 to 10\n'
        'R = 5.0\n'
        'A_3 = 2.0\n'
        'a = 1.5\n'
        'i = 3\n'
        f'{linear}\n'
        'print by "phi = +xxx.xxxxx": phi\n'
        'stop 0\n'
    )
    print("program:\n" + prog)
    import io
    buf = io.StringIO()
    md.run_source(prog, "", out=buf)
    # hand-check: R^2=25, -1 ->24, /A_3=2 ->12, +3*a=4.5 -> 16.5
    print("interpreter output:", buf.getvalue().strip())
    print("hand check: (5^2 - 1)/2 + 3*1.5 = 24/2 + 4.5 = 16.5")


if __name__ == "__main__":
    sys.path.insert(0, __file__.rsplit("/", 1)[0])
    _run_demo()
