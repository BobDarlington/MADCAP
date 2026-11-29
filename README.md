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
```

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
