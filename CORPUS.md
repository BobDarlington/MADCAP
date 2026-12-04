# MADCAP code corpus — real programs from the 1960s papers

A catalog of every genuine MADCAP program or fragment found in the source
documents, with its citation, what it does, the language features it uses, and
whether the interpreter in this repo runs it today. Until tested 1960s source
arrives from the historians, these paper listings are the only "real" MADCAP we
have — and, as Figure 1 showed, published figures are *illustrations* and may not
run as printed (typos, simplifications). Each entry notes that.

Status key: **RUNS** (committed as a tested example) · **ROADMAP** (faithfully
transcribed, needs listed features) · **CATALOG** (present in the docs, needs a
whole subsystem such as device I/O).

---

## 1. Figure 1 — unrestricted partitions  ·  Wells 1963 (CACM, p. 35)
**Status: RUNS (corrected) / ROADMAP (as printed)**

Euler pentagonal recurrence for `Pₙ`, n = 1…200.
- `examples/fig1_as_printed.mad` — faithful transcription. Executes every
  construct but **prints all zeros**: the figure has `P₀ = 0` and only *adds*
  terms, omitting the alternating `(−1)^{k+1}` sign. A structural illustration,
  not a runnable numeric program (or an uncorrected typo — unverified).
- `examples/ex6_fig1_partitions.mad` — corrected (`P₀ = 1` + the sign). Produces
  the true partition numbers `1,2,3,5,7,11,15,22,30,42,…`, checked in
  `test_examples.py`.
- Features: comma-list `for`, `for k = 1 to infinity`, `loop back` nested in an
  `if`, `go to` into a nested label, `→` assignment, named `format` /
  `Print using format`, capitalized keywords. All supported.

## 2. Sum of squares  ·  Wells 1963 (CACM, p. 35)
**Status: RUNS**

`y = a + Σ_{i=1}^{100} |aᵢ − bᵢ|²`, the paper's source-to-source loop example.
- `examples/ex7_sum_of_squares.mad` — linearized (`exp`/`ind` → `^`/`_`, the
  compiler-introduced name `(SUM 1)` → a plain accumulator `S`). With test data
  `aᵢ=i, bᵢ=i−1` it yields `y = 100.0`.
- Features: `subscript range`, `for … to`, `→` assignment into array elements,
  `|…|²`. All supported.

## 3. The page-33 two-dimensional map  ·  Wells 1963 (CACM, p. 33)
**Status: RUNS**

`φ = (R² − 1)/Aᵢ + 3a`, entered as a 2-D displayed formula.
- `examples/ex5_displayed.mad2d` — a `{{{ }}}` block run through the formula
  front end (division reduction + script analysis) → `(R^2 - 1)/(A_i) + 3*a` →
  16.5. Demonstrates the 2-D pipeline, not just the evaluator.

## 4. "Calculation of Z*-factor coefficients"  ·  1966 manual, Appendix I
**Status: ROADMAP (nearly there)** — the flagship real program; transcribed in
`examples/appendixI_zfactor.mad`. Working down this feature list was the point of
the exercise, and **10 of 11 items are now implemented** (locked in by
`test_features.py`):

| # | Feature it uses | Have? |
|---|---|---|
| 1 | compound quantifier `for i = 0,1,…; j = 0,3,…` (two index phrases joined by `;`) | ✓ |
| 2 | `Z*` word-name with a `*` **modifier** | by convention — write `Zstar` (`*` = multiply in the markup) |
| 3 | several statements after `if …:` (`a+1 → a, go to #4000`) | ✓ |
| 4 | number-type casts `(20 characters) Format = …`, `number type: …` | ✓ (parsed; types not enforced) |
| 5 | `print by Format:` where the format is a **string variable** | ✓ |
| 6 | sense-light test `sense 3 is on` (and `turn on lights …`) | ✓ |
| 7 | `if b is even` / `is odd` predicate | ✓ |
| 8 | `otherwise` (else clause) | ✓ |
| 9 | constant-array initializers `subscript range: Constant₀ to 4: 21.16, 2.37×10⁻², π, π/4, 19` | ✓ |
| 10 | the constant `π` (`pi`) | ✓ |
| 11 | two-dimensional arrays `Z*₁ to 10, 1 to 7` with `Z*_(i,j)` | indexing works; `subscript range` bounds not enforced |
| 12 | displayed division inside the Z* formula | ✓ (via front end) |
| 13 | `exit from loop`, `go to #label`, procedures (`coef(a,b)`) | ✓ |

The remaining gap is only the **`Z*` name** (item 2): since `*` is the markup's
multiply, a `*`-modified name is written as a plain identifier (`Zstar`). With
that substitution and test input data (`I_MAX`, `c`, the `R` array), Appendix I
is now within reach of a full end-to-end run — the next milestone. Its output
can't be validated against a known answer, so it needs careful data setup rather
than new language features.

## 5. Cal Comp plot of y = x²  ·  "Example of the Use of Cal Comp Plotting Routines"
**Status: CATALOG**

A real MADCAP program that scales axes and plots `y = x²` using the library
routines `ccprime`, `ccscaler`, `ccaxis`, `ccplot`, `ccsymbol`, `ccempty`
(output to magnetic tape for an off-line plotter). Needs the device-I/O
subsystem (tape + plotter) and the Cal Comp routine library, so it is
reference-only for now. The source is a scanned image (no text layer); a
faithful transcription is deferred until plotter support exists to test it
against.

## 6. Loop-translation fragments  ·  Wells 1963 (CACM, p. 35)
**Status: CATALOG (illustrative)**

The paper's hand-expansions of `for i = 0, 2, …, I` and `for j = 0 to infinity`
into incrementing/testing statements with `#(loop back)` / `#(test)` labels.
These illustrate the compiler's internal source-to-source step rather than being
programs to run; our interpreter performs the equivalent loop control directly.

## 7. Earlier dialects  ·  1956 memo, 1959 MADCAP II manual, 1962 newsletters
**Status: CATALOG (not yet extracted / older syntax)**

- **1956** ("Mathematical and Descriptive Coding Assembly Program") uses the
  *original* syntax: numbered groups `#nn`, `go to#27 thru#32`, loops
  `for i = 0(1)I do#43 thru#19`, header information statements ending in `end`.
  Different enough from MADCAP V that it would need its own front end.
- **1959 MADCAP II** (66 pp.) contains worked examples in its Algebra, Control,
  and Code-Efficiency chapters — not yet transcribed (scanned pages).
- **1962 newsletters** show feature snippets (product notation, `place … at`,
  the first procedures) rather than complete programs.

---

## Summary

- **Runnable paper-sourced programs today:** Fig 1 (corrected), the sum-of-squares,
  and the page-33 formula — all committed and tested.
- **Nearest real target:** Appendix I. Items 1–10 above are the concrete feature
  backlog to run it.
- **Caveat carried throughout:** these are transcriptions of printed figures, so
  each is only as correct as the publication and my reading of a 60-year-old
  scan. When tested 1960s source arrives, re-run it against these — agreement
  validates the interpreter; disagreement shows where a paper simplified or where
  a transcription erred.
