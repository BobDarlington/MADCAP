# MADCAP interpreter (Python)

A small interpreter for a subset of **MADCAP** — the Los Alamos MANIAC II
language (MADCAP V, 1966 manual). **MANIAC** stands for *Mathematical
Analyzer, Numerical Integrator, and Computer, Model II*, the Los Alamos computer
MADCAP was written for; MANIAC II (1957) was the successor to the original
MANIAC of 1952. The interpreter runs a range of example programs — four core
examples plus several transcribed from the original papers — and produces their
correct, expected output.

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
python test_examples.py          # runs the example programs and checks the results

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
multiplier — `a·(B+C)/D` — exactly as the paper specifies. Super- and
subscripts are read *adjacent* to their base (a script sits directly against
the character it modifies, `x²` not `x  ²`), so several scripted terms can share
one expression — `dxm² + dym²` linearizes to `dxm^2 + dym^2` without the `+`
stealing the second exponent. The front end is a prototype: it handles nested
displayed division, numeric exponents, and array indices, but not yet the full
composed-character set, red/black colour, or the exponent-vs-modifier subtleties
for every case.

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

These four are the core set. Several more are transcribed from the original
papers (detailed in the sections below and in `CORPUS.md`):

5. **ex5_displayed** — the page-33 formula `φ = (R² − 1)/Aᵢ + 3a`, entered as a
   2-D displayed formula and run through the front end. → `phi = + 16.50000`
6. **ex6_fig1_partitions** — Wells's Figure 1 partition program (corrected).
   → `1, 2, 3, 5, 7, 11, 15, 22, 30, 42, …`
7. **ex7_sum_of_squares** — Wells's source-to-source loop example. → `y = +100.0`
8. **appendixI_run** — the 1966 manual's Z*-factor coefficient program; prints
   the full 10×7 coefficient table (70 lines). See the Appendix I section below.

(`fig1_as_printed.mad` and `appendixI_zfactor.mad` are faithful reference
transcriptions, discussed in their own sections.)

One further example is **not** from the papers:

9. **eos_montecarlo** — an *invented* MADCAP program that renders the method of
   Metropolis, Rosenbluth, Rosenbluth, Teller & Teller, *"Equation of State
   Calculations by Fast Computing Machines,"* J. Chem. Phys. **21**, 1087 (1953)
   — the paper that introduced the Metropolis algorithm, run on the Los Alamos
   MANIAC. It does a scaled-down Metropolis Monte Carlo for 2-D rigid disks
   (16 disks, the paper's own middle-square random numbers), and leans on the
   2-D front end: the overlap test `ratio = (dxm² + dym²)/diam²` and the
   pressure relation `Z = 1 + diam²·q/2` are written as displayed formulae.
   That 1953 work predated MADCAP (1956) and ran as hand-coded MANIAC
   instructions, so this is a demonstration, not historical code, and its
   numbers are illustrative — not a reproduction of the paper's 224-particle
   Table I. Run: `python madcap.py examples/eos_montecarlo.mad`.

## What is and isn't implemented

**Implemented:** real + integer + word-set values; `+ - * / ^`, abs/cardinality
`|…|`, set union/intersection/difference and membership; `=` assignment, `→`
(`->`) assignment with the sides swapped, and multi-target assignment; `#`
labels and `go to`, including **`go to` into a label nested inside an enclosing
block**; `for V = a to b`, `for V = a to infinity` (unbounded), and the
`for V = t1, t2, …, E` comma-list form (step inferred from the first two
terms); `while`, `until`, `if`/`unless`, `exit from loop`, `loop back`;
`read`/`print`/`print by "fmt"` with `for`-quantified I/O lists; **named formats
(`format N| …`) and `Print using format N| …`**; procedures with transitory
arguments and a result line; a handful of library functions (`sqrt`, `exp`,
`log`, `sin`, …); the manual's numeric format fields (`x d m D`, sign, decimal
point); and **case-insensitive keywords** (`Stop`, `Print`, `The end`, … as the
manual allows).

Also implemented, from the Appendix I feature list (see `CORPUS.md`): compound
quantifiers (`for i = 0,1,…; j = 0,3,…`), the `is even`/`is odd` predicate,
`otherwise` (else), several statements after `if …:`, sense lights
(`sense N is on`, `turn on lights …`), the constant `π` (`pi`), number-type casts
`(20 characters) …`, `print by` a format held in a string variable, and
constant-array initializers (`subscript range: C_0 to 4: …`). Locked in by
`test_features.py`.

Also implemented: **multi-dimensional subscripts** — `Z*_(i,j)` (written
`Zstar_(i,j)`) reads and assigns via a tuple key — and the comma-list `for`
with its bound written directly after the ellipsis (`for k = i, i+1, ... IMAX`),
the manual's form.

**Not yet implemented** (documented in the language reference): the full
number-type *system* (precise/complex arithmetic, conversions — casts parse but
types aren't enforced), enforcement of `subscript range` bounds, `with`-nested
iteration, procedure *stationary* arguments, `*`/`'` **name modifiers** (write
modified names like `Z*` as plain identifiers such as `Zstar`, since `*` is
multiply), the complete format language (hex/oct/bin fields, repeats, scientific
I/O), and the MANIAC device I/O (tape/disk/plotter). This is a faithful core, not
the whole 1966 language.

### Figure 1 (Wells 1963, p. 35): the partition program

The paper's complete example — computing the number of unrestricted partitions
`Pₙ` via Euler's pentagonal recurrence — now runs. `examples/fig1_as_printed.mad`
is a faithful transcription; it executes correctly but prints all zeros, because
the figure as printed has `P₀ = 0` and only *adds* terms (the alternating
pentagonal sign isn't shown). `examples/ex6_fig1_partitions.mad` is the corrected
version (`P₀ = 1` and the `(−1)^{k+1}` sign); it reproduces the known partition
numbers `1, 2, 3, 5, 7, 11, 15, 22, 30, 42, …` and is checked in
`test_examples.py`. Between them they exercise every feature listed above.

### Appendix I (1966 manual): the Z*-factor coefficient program

The manual's flagship worked program, "Calculation of Z*-factor coefficients",
now runs end-to-end:

```
python madcap.py examples/appendixI_run.mad --input examples/appendixI_run.in
```

It prints the full 10×7 table of `Z*` coefficients (70 lines) and exercises every
feature in the list above at once: a compound quantifier, an unbounded loop with
`exit from loop`, comma-list `for`, a two-dimensional array `Zstar_(i,j)`, the
`coef(a,b)` procedure with `is even`/`otherwise`, the constant array, `π`, a
number-type cast, a format held in a variable, sense lights, and `go to` into a
nested label. `examples/appendixI_zfactor.mad` is the faithful reference
transcription; `appendixI_run.mad` is the runnable adaptation (only the changes
the plain-text markup forces, plus chosen test data — the paper prints no sample
run, so the **numbers are illustrative, not physical**). See `CORPUS.md` item 4.

See `MADCAP_language_reference.md` (in the parent folder) for the full
language description this interpreter is based on.
