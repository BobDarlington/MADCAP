# MADCAP interpreter (Python)

A small interpreter for a subset of **MADCAP** — the Los Alamos MANIAC II
language (MADCAP V, 1966 manual). It runs the four example programs and
produces their correct, expected output.

## Why a "markup" form instead of the real syntax

Real MADCAP source was **two-dimensional and colored**, and neither survives
in a plain-text file:

- **Color was semantic.** The same glyph meant different things in red vs
  black: red `( )` = set braces `{ }`; red `+ − × /` = set union /
  difference / intersection / shift; red `"` = string/format delimiter,
  black `"` = comment.
- **Layout was semantic.** Superscripts/subscripts were real half-line shifts
  on the Flexowriter (`x²`, `Rᵢ`), and division was *displayed* with the
  numerator stacked over the denominator.

This interpreter therefore reads a **linearized markup** of MADCAP. It is the
same move the 1966 manual itself makes when it prints examples in one color
and adds a bracketed note like `[red ( ) for { }]`.

### Markup conventions

| MADCAP (on the Flexowriter) | This markup | Meaning |
|---|---|---|
| `×` (red or black)          | `*`         | multiply |
| `/`                         | `/`         | divide |
| `x²` (superscript)          | `x^2`       | exponent |
| `Rᵢ` (subscript)            | `R_i`       | array element |
| red `( )` tabulation        | `{ }`       | set / word-set literal |
| red `+` between sets        | `+` or `U`  | set union |
| red `−` between sets        | `~`         | set subtraction |
| `× ` between sets           | `*`         | set intersection |
| `\|expr\|`                  | `\|expr\|`  | absolute value / set cardinality |
| displayed division          | `(a)/(b)`   | linear quotient |
| any red/black note          | `[ ... ]`   | annotation; ignored |
| red `"..."`                 | `"..."`     | string / print format |
| black `"..."` (whole line)  | `"..."`     | comment |

Everything else is as in the manual: `=` assignment, `#n` labels,
`go to #n`, `for V = a to b`, `while C`, `until C`, `if C`, indentation for
control scope, `read:` / `print:` / `print by "fmt":`, `stop`, and
procedures written `(... name(args) ... name(args) = expr ...)`.

Labels live in a column to the **left** of the statement margin (as on the
real coding form); indentation is measured from the statement margin, so a
`#200` label does not change a line's block level.

## Running

```
python madcap.py examples/ex1_sum.mad --input examples/ex1_sum.in
python madcap.py examples/ex2_factorial.mad --input-string "5"
python madcap.py examples/ex3_newton.mad
python madcap.py examples/ex4_sets.mad
python test_examples.py          # runs all four and checks the results

python frontend.py               # demo of the 2-D formula front end
python test_frontend.py          # checks the front end + end-to-end path
```

## The two-dimensional front end (`frontend.py`)

The interpreter above starts from *already-linear* markup. Real MADCAP started
from a **two-dimensional, displayed** formula typed on a Flexowriter, and Wells's
1963 CACM paper describes turning that into one line in three steps: **formula
mapping** (build a 2-D map of the page), **division reduction** (parenthesize
each numerator/denominator and replace the underscore bar with `/`, honouring the
*length and covering* of the bars), and **script analysis** (linearize scripts
via the internal `exp`/`ind`). `frontend.py` implements that pipeline.

Its input is a plain-text stand-in for the printed page: a **grid** of lines where
a run of `_` is a division bar, a character one row above its base is a
superscript, and one row below is a subscript. It emits the linear markup the
interpreter consumes, so the whole path is:

```
   2-D grid  --frontend.linearize-->  linear markup  --madcap-->  value
```

The paper's page-33 example, `φ = (R² − 1)/Aᵢ + 3a`, is entered as

```
          2
         R - 1
phi =    _______    + 3a
         A
          i
```

and linearizes to `phi = (R^2 - 1)/(A_i) + 3*a`, which evaluates correctly
(e.g. R=5, A₃=2, a=1.5, i=3 → 16.5). Because interpretation depends on a bar's
*covering span*, a coefficient typed to the left of a short bar becomes a
multiplier — `a·(B+C)/D` — exactly as the paper specifies. The front end is a
prototype: it handles nested displayed division, numeric exponents, and array
indices, but not yet the full composed-character set, red/black colour, or the
exponent-vs-modifier subtleties for every case.

### Using 2-D formulae inside a program

The front end is wired into the interpreter: a program may contain a displayed
formula delimited by lines that are exactly `{{{` and `}}}`. The interpreter
expands each block (division reduction + script analysis) before parsing, taking
array names from the program's own `subscript range` declarations. The
indentation of the `{{{` line is preserved, so a displayed formula can sit inside
an indented control block. See `examples/ex5_displayed.mad2d`:

```
subscript range A_0 to 10
R = 5.0
A_3 = 2.0
a = 1.5
i = 3
{{{
          2
         R - 1
phi =    _______    + 3a
         A
          i
}}}
print by "phi = +xxx.xxxxx": phi
stop 0
```

```
python madcap.py examples/ex5_displayed.mad2d                 # -> phi = + 16.50000
python madcap.py examples/ex5_displayed.mad2d --emit-linear   # show the expansion only
```

`--emit-linear` prints the program with every `{{{ }}}` block replaced by its
one-line form, without running it — handy for checking how a displayed formula
was interpreted.

Input for `read:` comes from `--input FILE`, `--input-string "..."`, or
stdin, as whitespace-separated tokens. Reading past the end of input halts
the program (the manual's "read at end" behaviour).

## The examples

1. **ex1_sum** — reads N and N reals, prints their sum with the format
   `"sum = +xx.xxxxx"`, loops until the input runs out.
   → `sum = + 6.00000` / `sum = +12.00000`
2. **ex2_factorial** — a `fact(k)` procedure; reads n, prints `n! = …`.
   → `5! = 120`
3. **ex3_newton** — Newton's method for √C using the linearized quotient
   `(x^2 - C)/(2*x)` under an `until` loop.
   → `1.414213562`
4. **ex4_sets** — word-set union and membership.
   → `4 is present` / `{0, 2, 3, 4, 5, 7}`

## What is and isn't implemented

**Implemented:** real + integer + word-set values; `+ - * / ^`, abs/cardinality
`|…|`, set union/intersection/difference and membership; assignment and
multi-target assignment; `#` labels and `go to`; `for … to`, `while`, `until`,
`if`/`unless`, `exit from loop`, `loop back`; `read`/`print`/`print by "fmt"`
with `for`-quantified I/O lists; procedures with transitory arguments and a
result line; a handful of library functions (`sqrt`, `exp`, `log`, `sin`, …);
and the manual's numeric format fields (`x d m`, sign, decimal point).

**Not yet implemented** (documented in the language reference, straightforward
to add): the full number-type system (precise/complex/string/set-with-ranges/
label), number-type declarations and conversions, `with`-nested iteration,
procedure *stationary* arguments, variable transfer of control, the complete
format language (hex/oct/bin fields, repeats, scientific I/O), and the MANIAC
device I/O (tape/disk/plotter). This is a faithful core, not the whole 1966
language.

See `MADCAP_language_reference.md` (in the parent folder) for the full
language description this interpreter is based on.
