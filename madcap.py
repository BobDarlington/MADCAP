#!/usr/bin/env python3
"""
madcap.py  --  a small interpreter for a subset of the MADCAP language
(Los Alamos, MANIAC II, MADCAP V, 1966 manual).

Because MADCAP's source was two-dimensional and *colored* (red vs black
glyphs carried meaning) and neither survives in plain text, this interpreter
reads a LINEARIZED MARKUP form of MADCAP.  The conventions:

  *   multiplication (MADCAP red/black  x  glyph)        ->  *
  /   division                                           ->  /
  ^   exponent / superscript   ( x^2  ==  x squared )    ->  ^
  _   subscript                ( R_i  ==  R sub i )      ->  _
  { } set / word-set literal   (MADCAP typed red parens) ->  { }
  + between two sets  = union ;  'U' is also accepted as union
  ~ between two sets  = set subtraction
  | expr |  = absolute value (numbers) or cardinality (sets)
  [ ... ]   = a red/black annotation note; ignored (stripped) like the manual does
  " ... "   = a character string / format field, OR, on a line by itself,
              a black-quote comment (exactly the manual's two uses of ").

Everything else follows the 1966 manual: '=' assignment, '#n' labels,
'go to #n', 'for V = a to b', 'while C', 'until C', 'if C', indentation for
control scope, 'read:'/'print:'/'print by "fmt":', procedures written
'(... name(args) ... name(args) = expr ...)', and 'stop'.

Usage:
    python madcap.py program.mad                 # input (if any) from stdin
    python madcap.py program.mad --input data    # input tokens from a file
    python madcap.py program.mad --input-string "3 1 2 3"
"""

import sys
import re
import argparse

try:
    import frontend as _frontend        # the 2-D displayed-formula front end
except Exception:                       # pragma: no cover - optional
    _frontend = None

# --------------------------------------------------------------------------
# Values
# --------------------------------------------------------------------------
# real  -> Python float
# integer constant written without a '.' -> Python int
# word-set / set -> Python frozenset of ints
# string -> Python str


class MadSet(frozenset):
    """A MADCAP word-set/set value (subset of the non-negative integers)."""
    def __repr__(self):
        return "{" + ", ".join(str(n) for n in sorted(self)) + "}"


# --------------------------------------------------------------------------
# Control-flow signals
# --------------------------------------------------------------------------
class Goto(Exception):
    def __init__(self, label): self.label = label


class StopProgram(Exception):
    def __init__(self, code=None): self.code = code


class ExitLoop(Exception):
    pass


class LoopBack(Exception):
    pass


# --------------------------------------------------------------------------
# Lexer
# --------------------------------------------------------------------------
TOKEN_RE = re.compile(r"""
      (?P<WS>[ \t]+)
    | (?P<ELLIPSIS>\.\.\.)
    | (?P<NUMBER>\d+\.\d+|\.\d+|\d+)
    | (?P<STRING>"[^"]*")
    | (?P<LABEL>\#\d+)
    | (?P<ARROW>->)
    | (?P<LE><=) | (?P<GE>>=) | (?P<NE>!=|/=)
    | (?P<NAME>[A-Za-z][A-Za-z0-9]*)
    | (?P<OP>[_^+\-*/=<>|{}(),:;~])
""", re.VERBOSE)


class Tok:
    __slots__ = ("kind", "val")
    def __init__(self, kind, val):
        self.kind, self.val = kind, val
    def __repr__(self):
        return f"{self.kind}:{self.val}"


def tokenize(line):
    toks = []
    i = 0
    while i < len(line):
        m = TOKEN_RE.match(line, i)
        if not m:
            raise SyntaxError(f"cannot tokenize near: {line[i:]!r}")
        i = m.end()
        kind = m.lastgroup
        if kind == "WS":
            continue
        val = m.group()
        if kind == "NUMBER":
            val = float(val) if ("." in val) else int(val)
        elif kind == "STRING":
            val = val[1:-1]
        elif kind == "LABEL":
            val = int(val[1:])
        toks.append(Tok(kind, val))
    return toks


# --------------------------------------------------------------------------
# Line preprocessing: indentation, label column, comments, [..] notes
# --------------------------------------------------------------------------
class Line:
    def __init__(self, indent, label, toks, raw):
        self.indent = indent
        self.label = label          # int or None
        self.toks = toks            # list[Tok]  (without the leading label)
        self.raw = raw


def strip_notes(s):
    # remove [ ... ] annotation notes (red/black reminders), manual-style
    return re.sub(r"\[[^\]]*\]", "", s)


def preprocess(text):
    lines = []
    for raw in text.splitlines():
        # tab -> treat as 4 cols for indentation; keep content
        expanded = raw.replace("\t", "    ")
        stripped = expanded.lstrip(" ")
        leading = len(expanded) - len(stripped)
        # a label (#n) sits in a label column to the LEFT of the statement
        # margin; the statement's indent is the column of its first real token.
        label = None
        m = re.match(r"#(\d+)[ \t]*", stripped)
        if m:
            label = int(m.group(1))
            indent = leading + m.end()
            rest = stripped[m.end():]
        else:
            indent = leading
            rest = stripped
        body = strip_notes(rest).strip()
        if not body:
            continue
        # full-line black-quote comment:  "....."
        if body.startswith('"') and body.endswith('"') and body.count('"') == 2:
            continue
        toks = tokenize(body)
        if not toks:
            continue
        lines.append(Line(indent, label, toks, body))
    return lines


# --------------------------------------------------------------------------
# AST
# --------------------------------------------------------------------------
class Stmt:
    def __init__(self, kind, **kw):
        self.kind = kind
        self.__dict__.update(kw)
        self.label = None
        self.body = []          # nested block (indented children)
    def __repr__(self):
        return f"<{self.kind} {self.__dict__.get('op','')}>"


# --------------------------------------------------------------------------
# Parser: expressions (Pratt-ish, recursive descent)
# --------------------------------------------------------------------------
class Expr:
    pass


class Num(Expr):
    def __init__(self, v): self.v = v
class Str(Expr):
    def __init__(self, v): self.v = v
class Var(Expr):
    def __init__(self, name): self.name = name
class Sub(Expr):                      # subscripted reference  name_index
    def __init__(self, name, index): self.name, self.index = name, index
class SetLit(Expr):
    def __init__(self, elems): self.elems = elems
class Unary(Expr):
    def __init__(self, op, e): self.op, self.e = op, e
class Abs(Expr):
    def __init__(self, e): self.e = e
class Bin(Expr):
    def __init__(self, op, l, r): self.op, self.l, self.r = op, l, r
class Call(Expr):
    def __init__(self, name, args): self.name, self.args = name, args


class EParser:
    def __init__(self, toks):
        self.toks = toks
        self.i = 0

    def peek(self):
        return self.toks[self.i] if self.i < len(self.toks) else None

    def next(self):
        t = self.toks[self.i]
        self.i += 1
        return t

    def at(self, kind=None, val=None):
        t = self.peek()
        if t is None:
            return False
        if kind and t.kind != kind:
            return False
        if val is not None and t.val != val:
            return False
        return True

    def eat(self, kind=None, val=None):
        if not self.at(kind, val):
            got = self.peek()
            raise SyntaxError(f"expected {kind} {val}, got {got}")
        return self.next()

    # expression grammar -------------------------------------------------
    def parse(self):
        return self.additive()

    def additive(self):
        e = self.multiplicative()
        while self.at("OP", "+") or self.at("OP", "-") or self.at("NAME", "U") or self.at("OP", "~"):
            op = self.next().val
            r = self.multiplicative()
            e = Bin("U" if op == "U" else op, e, r)
        return e

    def multiplicative(self):
        e = self.unary()
        while self.at("OP", "*") or self.at("OP", "/"):
            op = self.next().val
            r = self.unary()
            e = Bin(op, e, r)
        return e

    def unary(self):
        if self.at("OP", "-"):
            self.next()
            return Unary("-", self.unary())
        if self.at("OP", "+"):
            self.next()
            return self.unary()
        return self.power()

    def power(self):
        e = self.primary()
        if self.at("OP", "^"):
            self.next()
            r = self.unary()        # right-assoc, allow -exp
            return Bin("^", e, r)
        return e

    def primary(self):
        t = self.peek()
        if t is None:
            raise SyntaxError("unexpected end of expression")
        if t.kind == "NUMBER":
            self.next()
            return Num(t.val)
        if t.kind == "STRING":
            self.next()
            return Str(t.val)
        if self.at("OP", "|"):          # |expr|  absolute value / cardinality
            self.next()
            e = self.additive()
            self.eat("OP", "|")
            return Abs(e)
        if self.at("OP", "("):
            self.next()
            e = self.additive()
            self.eat("OP", ")")
            return e
        if self.at("OP", "{"):          # set literal
            self.next()
            elems = []
            if not self.at("OP", "}"):
                elems.append(self.additive())
                while self.at("OP", ","):
                    self.next()
                    elems.append(self.additive())
            self.eat("OP", "}")
            return SetLit(elems)
        if t.kind == "NAME":
            self.next()
            name = t.val
            # function / procedure call:  name(args)
            if self.at("OP", "("):
                self.next()
                args = []
                if not self.at("OP", ")"):
                    args.append(self.additive())
                    while self.at("OP", ","):
                        self.next()
                        args.append(self.additive())
                self.eat("OP", ")")
                return Call(name, args)
            # subscript:  name_index
            if self.at("OP", "_"):
                self.next()
                idx = self.subscript_index()
                return Sub(name, idx)
            return Var(name)
        raise SyntaxError(f"unexpected token {t}")

    def subscript_index(self):
        # a single name, number, or (expr) -- or (expr, expr, ...) for a
        # multi-dimensional array (e.g. Z*_(i,j) in the 1966 Appendix I program)
        if self.at("OP", "("):
            self.next()
            parts = [self.additive()]
            while self.at("OP", ","):
                self.next()
                parts.append(self.additive())
            self.eat("OP", ")")
            return parts if len(parts) > 1 else parts[0]
        t = self.peek()
        if t.kind == "NUMBER":
            self.next()
            return Num(t.val)
        if t.kind == "NAME":
            self.next()
            base = Var(t.val)
            # allow R_i+1 style?  keep simple: single token
            return base
        raise SyntaxError(f"bad subscript index {t}")


# --------------------------------------------------------------------------
# Parser: conditions
# --------------------------------------------------------------------------
REL = {"=": "=", "NE": "!=", "<": "<", ">": ">", "LE": "<=", "GE": ">="}


class Cond:
    def __init__(self, kind, **kw):
        self.kind = kind
        self.__dict__.update(kw)


def parse_condition(toks):
    """Parse 'expr REL expr' | 'expr in setexpr' | 'expr is even/odd' |
    'sense N[,M...] is/are on/off' | with and/or chaining."""
    p = EParser(toks)

    def one():
        # sense-light test:  sense 3 is on   /   sense 2, 3, and 6 are off
        if p.at("NAME", "sense"):
            p.next()
            nums = []
            while p.peek() and not (p.at("NAME", "is") or p.at("NAME", "are")):
                t = p.next()
                if t.kind == "NUMBER":
                    nums.append(int(t.val))
            if p.at("NAME", "is") or p.at("NAME", "are"):
                p.next()
            on = p.at("NAME", "on")
            if p.peek():
                p.next()
            return Cond("sense", nums=nums, on=on)

        left = p.additive()
        t = p.peek()
        if t and t.kind == "NAME" and t.val == "in":
            p.next()
            right = p.additive()
            return Cond("in", left=left, right=right)
        if t and t.kind == "NAME" and t.val == "is":
            p.next()
            w = p.next().val.lower() if p.peek() else ""
            if w in ("even", "odd"):
                return Cond(w, expr=left)
            if w == "not" and p.at("NAME", "in"):
                p.next()
                return Cond("notin", left=left, right=p.additive())
            if w == "in":
                return Cond("in", left=left, right=p.additive())
            if w in ("on", "off"):            # 'light K is on' style
                return Cond("sense", nums=[int(left.v)] if isinstance(left, Num) else [], on=(w == "on"))
            raise SyntaxError(f"unknown 'is {w}' condition")
        if t and (t.kind in ("NE", "LE", "GE") or (t.kind == "OP" and t.val in ("=", "<", ">"))):
            op = REL[t.kind] if t.kind in ("NE", "LE", "GE") else t.val
            p.next()
            right = p.additive()
            return Cond("rel", op=op, left=left, right=right)
        # bare expression used as truth (non-zero / non-empty)
        return Cond("truth", expr=left)

    node = one()
    while p.at("NAME", "and") or p.at("NAME", "or"):
        op = p.next().val
        rhs = one()
        node = Cond(op, left=node, right=rhs)
    return node


# --------------------------------------------------------------------------
# Parser: statements  (indentation-structured)
# --------------------------------------------------------------------------
class Program:
    def __init__(self, stmts, procs, formats=None):
        self.stmts = stmts
        self.procs = procs
        self.formats = formats or {}


def split_top(toks, kind_val):
    """split a token list at the first top-level (paren depth 0) ':' -> head,tail."""
    depth = 0
    for i, t in enumerate(toks):
        if t.kind == "OP" and t.val in "({":
            depth += 1
        elif t.kind == "OP" and t.val in ")}":
            depth -= 1
        elif depth == 0 and t.kind == "OP" and t.val == kind_val:
            return toks[:i], toks[i + 1:]
    return toks, None


def split_arrow(toks):
    """Split at the first top-level ARROW ('->') token -> (left, right)."""
    depth = 0
    for i, t in enumerate(toks):
        if t.kind == "OP" and t.val in "({":
            depth += 1
        elif t.kind == "OP" and t.val in ")}":
            depth -= 1
        elif depth == 0 and t.kind == "ARROW":
            return toks[:i], toks[i + 1:]
    return toks, None


def split_top_all(toks, val):
    """Split at every top-level (depth-0) OP token equal to `val`."""
    parts = [[]]
    depth = 0
    for t in toks:
        if t.kind == "OP" and t.val in "({":
            depth += 1
        elif t.kind == "OP" and t.val in ")}":
            depth -= 1
        if depth == 0 and t.kind == "OP" and t.val == val:
            parts.append([])
        else:
            parts[-1].append(t)
    return parts


def split_commas(toks):
    """Split a token list at top-level (depth-0) commas."""
    parts = [[]]
    depth = 0
    for t in toks:
        if t.kind == "OP" and t.val in "({":
            depth += 1
        elif t.kind == "OP" and t.val in ")}":
            depth -= 1
        if depth == 0 and t.kind == "OP" and t.val == ",":
            parts.append([])
        else:
            parts[-1].append(t)
    return [p for p in parts if p]


class Parser:
    def __init__(self, lines):
        self.lines = lines
        self.i = 0
        self.procs = {}
        self.formats = {}        # format number -> format string

    def parse_program(self):
        stmts = self.parse_block(0)
        return Program(stmts, self.procs, self.formats)

    def parse_block(self, min_indent):
        block = []
        while self.i < len(self.lines):
            ln = self.lines[self.i]
            if ln.indent < min_indent:
                break
            # procedure definition?
            if ln.toks and ln.toks[0].kind == "OP" and ln.toks[0].val == "(" and \
               len(ln.toks) > 1 and ln.toks[1].kind == "OP" and ln.toks[1].val == "." and False:
                pass  # handled below via raw detection
            if self.is_proc_start(ln):
                self.parse_procedure()
                continue
            self.i += 1
            stmt = self.parse_statement(ln)
            if stmt is not None:
                block.append(stmt)
        return block

    # --- procedures: lines bracketed by '(...' and '...)' -------------
    def is_proc_start(self, ln):
        return ln.raw.strip().startswith("(...")

    def parse_procedure(self):
        # gather raw lines from '(...' to the one containing '...)'
        buf = []
        first = self.lines[self.i].raw.strip()
        self.i += 1
        first = first[len("(..."):].strip()
        if "...)" in first:
            first = first.split("...)")[0].strip()
            buf.append((self.lines[self.i - 1].indent, first))
            self._finish_proc(buf)
            return
        if first:
            buf.append((self.lines[self.i - 1].indent, first))
        while self.i < len(self.lines):
            raw = self.lines[self.i].raw
            indent = self.lines[self.i].indent
            body = raw.strip()
            self.i += 1
            if "...)" in body:
                body = body.split("...)")[0].strip()
                if body:
                    buf.append((indent, strip_notes(body)))
                break
            buf.append((indent, strip_notes(body)))
        self._finish_proc(buf)

    def _finish_proc(self, buf):
        # buf[0] is the header 'name(params)'
        header = buf[0][1]
        htoks = tokenize(header)
        hp = EParser(htoks)
        name = hp.eat("NAME").val
        hp.eat("OP", "(")
        params = []
        if not hp.at("OP", ")"):
            params.append(hp.eat("NAME").val)
            while hp.at("OP", ","):
                hp.next()
                params.append(hp.eat("NAME").val)
        # build sub-lines for the body with their own indentation
        sublines = []
        for indent, body in buf[1:]:
            if not body:
                continue
            toks = tokenize(body)
            lab = None
            if toks and toks[0].kind == "LABEL":
                lab = toks[0].val
                toks = toks[1:]
            sublines.append(Line(indent, lab, toks, body))
        sub = Parser(sublines)
        body_stmts = sub.parse_block(0)
        self.procs[name] = (params, body_stmts)

    # --- a single statement (may own an indented child block) --------
    def parse_statement(self, ln):
        toks = ln.toks
        first = toks[0]
        # keywords may be capitalized (manual §2.3): match case-insensitively
        kw = first.val.lower() if first.kind == "NAME" else None

        # raw-text statements handled before tokenized parsing ----------
        raw = ln.raw.strip()
        low = raw.lower()
        if low.startswith("format ") and "|" in raw:
            m = re.match(r"format\s+(\d+)\s*\|(.*)$", raw, re.S)
            if m:
                self.formats[int(m.group(1))] = m.group(2)
                s = Stmt("noop"); s.label = ln.label
                return s
        if low.startswith("print using format"):
            m = re.match(r"print using format\s+(\d+)\s*\|(.*)$", raw, re.I | re.S)
            if m:
                s = Stmt("print", fmt=None, fmt_ref=int(m.group(1)),
                         items=self.parse_io_items(tokenize(m.group(2))))
                s.label = ln.label
                return s
        if low == "the end":
            s = Stmt("noop"); s.label = ln.label
            return s

        def attach_block_or_inline(stmt, rest):
            # rest = tokens after the control keyword's ':' (inline body) or None
            if rest:
                stmt.body = self.parse_inline_list(rest)
            else:
                stmt.body = self.parse_block(ln.indent + 1)

        if kw == "for":
            quant = toks[1:]
            head, tail = split_top(quant, ":")
            stmt = Stmt("for", quant=self.parse_quant(head))
            stmt.label = ln.label
            attach_block_or_inline(stmt, tail)
            return stmt

        if kw in ("while", "until"):
            rest = toks[1:]
            head, tail = split_top(rest, ":")
            stmt = Stmt(kw, cond=parse_condition(head))
            stmt.label = ln.label
            attach_block_or_inline(stmt, tail)
            return stmt

        if kw == "if" or kw == "unless":
            rest = toks[1:]
            head, tail = split_top(rest, ":")
            if tail is None:
                # maybe 'if COND, stmt'  -> split at first top-level comma
                head2, tail2 = split_top(rest, ",")
                if tail2 is not None:
                    head, tail = head2, tail2
            stmt = Stmt("if", cond=parse_condition(head), negate=(kw == "unless"),
                        else_body=[])
            stmt.label = ln.label
            attach_block_or_inline(stmt, tail)
            # optional 'otherwise' else-clause at the same indent as the if
            if self.i < len(self.lines):
                nxt = self.lines[self.i]
                if (nxt.indent == ln.indent and nxt.toks
                        and nxt.toks[0].kind == "NAME"
                        and nxt.toks[0].val.lower() == "otherwise"):
                    self.i += 1
                    orest = nxt.toks[1:]
                    ohead, otail = split_top(orest, ":")
                    if otail:
                        stmt.else_body = self.parse_inline_list(otail)
                    else:
                        stmt.else_body = self.parse_block(nxt.indent + 1)
            return stmt

        # non-control statements -----------------------------------------
        stmt = self.parse_simple(toks)
        if stmt is not None:
            stmt.label = ln.label
        return stmt

    IMPERATIVE = {"go", "stop", "loop", "exit", "print", "read", "type", "turn"}

    def parse_inline_list(self, toks):
        """One or more statements written inline after ':'. Separators: a
        top-level ';', or a top-level ',' immediately before an imperative
        keyword (manual §2.4) -- e.g. 'a+1 -> a, go to #4000'."""
        segments = [[]]
        depth = 0
        for i, t in enumerate(toks):
            if t.kind == "OP" and t.val in "({":
                depth += 1
            elif t.kind == "OP" and t.val in ")}":
                depth -= 1
            if depth == 0 and t.kind == "OP" and t.val == ";":
                segments.append([])
                continue
            if depth == 0 and t.kind == "OP" and t.val == ",":
                nxt = toks[i + 1] if i + 1 < len(toks) else None
                if nxt and nxt.kind == "NAME" and nxt.val.lower() in self.IMPERATIVE:
                    segments.append([])
                    continue
            segments[-1].append(t)
        out = []
        for seg in segments:
            if seg:
                out.append(self.parse_inline(seg))
        return out

    def parse_inline(self, toks):
        # a statement written inline after ':' — may itself be simple or 'for'
        # strip a leading 'then'/'let' that introduces the consequent
        if toks and toks[0].kind == "NAME" and toks[0].val.lower() in ("then", "let"):
            toks = toks[1:]
        if toks and toks[0].kind == "NAME" and toks[0].val.lower() == "for":
            quant = toks[1:]
            head, tail = split_top(quant, ":")
            stmt = Stmt("for", quant=self.parse_quant(head))
            stmt.body = self.parse_inline_list(tail) if tail else []
            return stmt
        return self.parse_simple(toks)

    def parse_quant(self, toks):
        """Quantifier forms. A single phrase returns (var, start, end, step)
        with end or step possibly None; several phrases joined by ';' return
        ('compound', [phrase, ...]) and advance together (manual §6.4.2).
            V = a to b                 -> (V, a, b, None)
            V = a to infinity          -> (V, a, None, None)     unbounded
            V = t1, t2, ..., E         -> (V, t1, E, t2 - t1)    stepped
            V = t1, t2, ...            -> (V, t1, None, t2 - t1)  unbounded
        """
        phrases = [p for p in split_top_all(toks, ";") if p]
        if len(phrases) > 1:
            return ("compound", [self.parse_quant(ph) for ph in phrases])

        p = EParser(toks)
        var = p.eat("NAME").val
        p.eat("OP", "=")
        rest = toks[p.i:]

        # 'to' form?
        idx = None
        depth = 0
        for k, t in enumerate(rest):
            if t.kind == "OP" and t.val in "({":
                depth += 1
            elif t.kind == "OP" and t.val in ")}":
                depth -= 1
            elif depth == 0 and t.kind == "NAME" and t.val == "to":
                idx = k
                break
        if idx is not None:
            start = EParser(rest[:idx]).additive()
            end_toks = rest[idx + 1:]
            if len(end_toks) == 1 and end_toks[0].kind == "NAME" \
               and end_toks[0].val == "infinity":
                return (var, start, None, None)      # unbounded
            return (var, start, EParser(end_toks).additive(), None)

        # comma-list form:  t1[, t2], ... [E]   or   t1[, t2], ..., E
        # The end bound may follow the ellipsis in the SAME comma-part (the
        # manual's 'for k = i, i+1, ... I_MAX') or after a comma ('..., E').
        parts = split_commas(rest)
        ell = next((i for i, pt in enumerate(parts)
                    if pt and pt[0].kind == "ELLIPSIS"), None)
        if ell is not None:
            before = parts[:ell]
            after_tokens = parts[ell][1:]        # tokens after '...' in its part
            after_parts = parts[ell + 1:]
            start = EParser(before[0]).additive()
            step = (Bin("-", EParser(before[1]).additive(), start)
                    if len(before) >= 2 else None)
            if after_tokens:
                end = EParser(after_tokens).additive()
            elif after_parts:
                end = EParser(after_parts[0]).additive()
            else:
                end = None                        # unbounded
            return (var, start, end, step)
        raise SyntaxError("for-quantifier needs 'to' or an 'a, b, ... [E]' list")

    TYPEWORDS = {"characters", "character", "digits", "digit", "bits", "bit",
                 "elements", "element", "real", "complex", "integer", "precise",
                 "set", "label", "string"}

    def parse_simple(self, toks):
        first = toks[0]
        kw = first.val.lower() if first.kind == "NAME" else None

        # strip a leading number-type cast:  (20 characters) Format = "..."
        if first.kind == "OP" and first.val == "(":
            depth = 0
            close = None
            for i, t in enumerate(toks):
                if t.kind == "OP" and t.val == "(":
                    depth += 1
                elif t.kind == "OP" and t.val == ")":
                    depth -= 1
                    if depth == 0:
                        close = i
                        break
            if close is not None:
                inside = toks[1:close]
                if any(t.kind == "NAME" and t.val.lower() in self.TYPEWORDS
                       for t in inside) and toks[close + 1:]:
                    return self.parse_simple(toks[close + 1:])

        # number-type declaration:  number type: ... (no runtime effect here)
        if kw == "number" and len(toks) > 1 and toks[1].val.lower() == "type":
            return Stmt("noop")

        if kw == "go":
            # go [to] #n
            for t in toks:
                if t.kind == "LABEL":
                    return Stmt("goto", target=t.val)
            raise SyntaxError("go without label")

        if kw == "stop":
            code = None
            if len(toks) > 1 and toks[1].kind == "NUMBER":
                code = toks[1].val
            return Stmt("stop", code=code)

        if kw == "read":
            return self.parse_io(toks, "read")

        if kw == "print" or kw == "type":
            return self.parse_io(toks, "print")

        if kw == "subscript" and len(toks) > 1 and toks[1].val.lower() == "range":
            body = toks[2:]
            if body and body[0].kind == "OP" and body[0].val == ":":
                body = body[1:]
            # constant-array initializer:  Name_lo to hi : v0, v1, ...
            rangepart, valpart = split_top(body, ":")
            if valpart is not None and rangepart and rangepart[0].kind == "NAME":
                name = rangepart[0].val
                lo = None
                for i, t in enumerate(rangepart):
                    if t.kind == "OP" and t.val == "_" and i + 1 < len(rangepart):
                        lo = EParser(rangepart[i + 1:i + 2]).additive()
                        break
                values = [EParser(v).additive() for v in split_commas(valpart)]
                return Stmt("const_array", name=name, lo=lo, values=values)
            return Stmt("subscript_range")   # declaration only; bounds not enforced

        if kw == "exit":
            # exit from loop
            return Stmt("exit_loop")
        if kw == "loop":
            return Stmt("loop_back")

        if kw == "turn":
            # turn on lights 0,2,and 3   /   turn 10 off   /   turn 2,3 on
            nums = [int(t.val) for t in toks if t.kind == "NUMBER"]
            on = any(t.kind == "NAME" and t.val.lower() == "on" for t in toks)
            return Stmt("turn", nums=nums, on=on)

        # procedure call as a statement:  name(args)
        if first.kind == "NAME" and len(toks) >= 2 and toks[1].kind == "OP" and toks[1].val == "(":
            # but could be assignment lvalue? no: assignment has '=' at depth0
            head, tail = split_top(toks, "=")
            if tail is None:
                e = EParser(toks).parse()
                return Stmt("expr", expr=e)

        # arrow assignment:  expr -> target[, target...]   (sides swapped)
        ahead, atail = split_arrow(toks)
        if atail is not None:
            expr = EParser(ahead).additive()
            targets = self.parse_targets(atail)
            return Stmt("assign", targets=targets, expr=expr)

        # assignment:  lvalue[,lvalue...] = expr
        head, tail = split_top(toks, "=")
        if tail is not None:
            targets = self.parse_targets(head)
            expr = EParser(tail).additive()
            return Stmt("assign", targets=targets, expr=expr)

        raise SyntaxError(f"cannot parse statement: {toks}")

    def parse_targets(self, toks):
        targets = []
        # split by commas at depth 0
        parts = [[]]
        depth = 0
        for t in toks:
            if t.kind == "OP" and t.val in "({":
                depth += 1
            elif t.kind == "OP" and t.val in ")}":
                depth -= 1
            if depth == 0 and t.kind == "OP" and t.val == ",":
                parts.append([])
            else:
                parts[-1].append(t)
        for part in parts:
            targets.append(EParser(part).primary())
        return targets

    def parse_io(self, toks, kind):
        # read [by "fmt"] : items     /    print [by "fmt"|Var] : items
        fmt = None
        fmt_var = None
        rest = toks[1:]
        if rest and rest[0].kind == "NAME" and rest[0].val.lower() == "by":
            nxt = rest[1]
            if nxt.kind == "STRING":
                fmt = nxt.val                 # literal format string
            else:
                fmt_var = nxt.val             # format held in a string variable
            rest = rest[2:]
        # drop leading ':'
        if rest and rest[0].kind == "OP" and rest[0].val == ":":
            rest = rest[1:]
        items = self.parse_io_items(rest)
        return Stmt(kind, fmt=fmt, fmt_var=fmt_var, items=items)

    def parse_io_items(self, toks):
        """Comma-separated items; an item may be 'for V=a to b : subitems'."""
        items = []
        parts = [[]]
        depth = 0
        for t in toks:
            if t.kind == "OP" and t.val in "({":
                depth += 1
            elif t.kind == "OP" and t.val in ")}":
                depth -= 1
            if depth == 0 and t.kind == "OP" and t.val == "," :
                parts.append([])
            else:
                parts[-1].append(t)
        for part in parts:
            if not part:
                continue
            if part[0].kind == "NAME" and part[0].val == "for":
                head, tail = split_top(part[1:], ":")
                quant = self.parse_quant(head)
                sub = self.parse_io_items(tail)
                items.append(("for", quant, sub))
            else:
                items.append(("expr", EParser(part).additive()))
        return items


# --------------------------------------------------------------------------
# Evaluator
# --------------------------------------------------------------------------
class Input:
    def __init__(self, text):
        self.toks = text.split() if text else []
        self.i = 0

    def read_number(self):
        if self.i >= len(self.toks):
            raise StopProgram()      # EOF halts the program, per read-at-end
        t = self.toks[self.i]
        self.i += 1
        return float(t) if ("." in t or "e" in t.lower()) else int(t)


class Interp:
    def __init__(self, program, inp, out):
        self.prog = program
        import math
        self.env = {"pi": math.pi}       # π is a predefined constant symbol
        self.arrays = {}         # name -> dict(index -> value)
        self.sense = set()       # sense lights currently "on"
        self.inp = inp
        self.out = out

    # ---- expression evaluation ----
    def sub_key(self, index):
        """Array key for a subscript: an int for a 1-D index, or a tuple of
        ints for a multi-dimensional one (e.g. Z*_(i,j) -> (i, j))."""
        if isinstance(index, list):
            return tuple(int(self.ev(x)) for x in index)
        return int(self.ev(index))

    def ev(self, e):
        if isinstance(e, Num):
            return e.v
        if isinstance(e, Str):
            return e.v
        if isinstance(e, Var):
            if e.name in self.env:
                return self.env[e.name]
            raise NameError(f"undefined name '{e.name}'")
        if isinstance(e, Sub):
            idx = self.sub_key(e.index)
            return self.arrays.get(e.name, {}).get(idx, 0.0)
        if isinstance(e, SetLit):
            return MadSet(int(self.ev(x)) for x in e.elems)
        if isinstance(e, Unary):
            v = self.ev(e.e)
            return -v
        if isinstance(e, Abs):
            v = self.ev(e.e)
            if isinstance(v, frozenset):
                return len(v)
            return abs(v)
        if isinstance(e, Bin):
            return self.ev_bin(e)
        if isinstance(e, Call):
            return self.call(e.name, [self.ev(a) for a in e.args])
        raise RuntimeError(f"cannot evaluate {e}")

    def ev_bin(self, e):
        op = e.op
        l = self.ev(e.l)
        r = self.ev(e.r)
        if isinstance(l, frozenset) or isinstance(r, frozenset):
            L = l if isinstance(l, frozenset) else self._as_set(l)
            R = r if isinstance(r, frozenset) else self._as_set(r)
            if op in ("+", "U"):
                return MadSet(L | R)
            if op == "~":
                return MadSet(L - R)
            if op == "*":
                return MadSet(L & R)       # intersection
            raise RuntimeError(f"bad set operator {op}")
        if op == "+": return l + r
        if op == "-": return l - r
        if op == "*": return l * r
        if op == "/":
            # integer/integer with exact result stays int-ish; else float
            return l / r
        if op == "^":
            return l ** r
        if op == "U":
            return MadSet(self._as_set(l) | self._as_set(r))
        raise RuntimeError(f"bad operator {op}")

    @staticmethod
    def _as_set(v):
        # a real integer in set context = {0,1,...,n-1}  (manual 2.2.4)
        n = int(v)
        return frozenset(range(n))

    # ---- conditions ----
    def truthy(self, c):
        if c.kind == "rel":
            l = self.ev(c.left); r = self.ev(c.right)
            return {"=": l == r, "!=": l != r, "<": l < r,
                    ">": l > r, "<=": l <= r, ">=": l >= r}[c.op]
        if c.kind in ("in", "notin"):
            x = int(self.ev(c.left))
            s = self.ev(c.right)
            s = s if isinstance(s, frozenset) else self._as_set(s)
            return (x in s) if c.kind == "in" else (x not in s)
        if c.kind == "even":
            return int(self.ev(c.expr)) % 2 == 0
        if c.kind == "odd":
            return int(self.ev(c.expr)) % 2 != 0
        if c.kind == "sense":
            if c.on:
                return all(n in self.sense for n in c.nums)
            return all(n not in self.sense for n in c.nums)
        if c.kind == "truth":
            v = self.ev(c.expr)
            return bool(v)
        if c.kind == "and":
            return self.truthy(c.left) and self.truthy(c.right)
        if c.kind == "or":
            return self.truthy(c.left) or self.truthy(c.right)
        raise RuntimeError("bad condition")

    # ---- procedures / library functions ----
    def call(self, name, args):
        if name in self.prog.procs:
            params, body = self.prog.procs[name]
            saved_env = self.env
            saved_arrays = self.arrays
            self.env = dict(zip(params, args))
            self.arrays = {}
            self._result = None
            try:
                self.exec_block(body)
            except StopProgram:
                raise
            res = self.env.get("__result__", self._result)
            self.env = saved_env
            self.arrays = saved_arrays
            return res
        # a few library functions
        import math
        lib = {
            "sqrt": math.sqrt, "exp": math.exp, "log": math.log,
            "sin": math.sin, "cos": math.cos, "tan": math.tan,
            "abs": abs, "ipt": lambda x: float(int(x)),
        }
        if name in lib:
            return lib[name](*args)
        raise NameError(f"unknown function/procedure '{name}'")

    # ---- statement execution ----
    def assign_target(self, tgt, value):
        if isinstance(tgt, Var):
            self.env[tgt.name] = value
        elif isinstance(tgt, Sub):
            idx = self.sub_key(tgt.index)
            self.arrays.setdefault(tgt.name, {})[idx] = value
        elif isinstance(tgt, Call):
            # procedure result assignment:  fact(k) = P
            self.env["__result__"] = value
            self._result = value
        else:
            raise RuntimeError(f"bad assignment target {tgt}")

    def exec_block(self, block):
        """Execute a block, resolving `go to` targets to labels in THIS block;
        a Goto for a label defined elsewhere propagates to the enclosing block
        (so `go to` can jump to a label nested at any level)."""
        labels = {s.label: idx for idx, s in enumerate(block) if s.label is not None}
        pc = 0
        while pc < len(block):
            try:
                self.exec_stmt(block[pc])
                pc += 1
            except Goto as g:
                if g.label in labels:
                    pc = labels[g.label]
                else:
                    raise

    def exec_stmt(self, st):
        k = st.kind
        if k == "assign":
            v = self.ev(st.expr)
            for t in st.targets:
                self.assign_target(t, v)
        elif k == "expr":
            self.ev(st.expr)
        elif k == "goto":
            raise Goto(st.target)
        elif k == "stop":
            raise StopProgram(st.code)
        elif k == "subscript_range" or k == "noop":
            pass
        elif k == "const_array":
            lo = int(self.ev(st.lo)) if st.lo is not None else 0
            d = self.arrays.setdefault(st.name, {})
            for off, vexpr in enumerate(st.values):
                d[lo + off] = self.ev(vexpr)
        elif k == "exit_loop":
            raise ExitLoop()
        elif k == "loop_back":
            raise LoopBack()
        elif k == "read":
            self.do_read(st)
        elif k == "print":
            self.do_print(st)
        elif k == "for":
            self.do_for(st)
        elif k == "while":
            while self.truthy(st.cond):
                try:
                    self.exec_block(st.body)
                except ExitLoop:
                    break
                except LoopBack:
                    continue
        elif k == "until":
            # loop until condition becomes true (test first)
            while not self.truthy(st.cond):
                try:
                    self.exec_block(st.body)
                except ExitLoop:
                    break
                except LoopBack:
                    continue
        elif k == "if":
            cond = self.truthy(st.cond)
            if st.negate:
                cond = not cond
            if cond:
                self.exec_block(st.body)
            elif getattr(st, "else_body", None):
                self.exec_block(st.else_body)
        elif k == "turn":
            for n in st.nums:
                if st.on:
                    self.sense.add(n)
                else:
                    self.sense.discard(n)
        else:
            raise RuntimeError(f"cannot execute {k}")

    GUARD = 50_000_000       # stop a runaway unbounded loop rather than hang

    def eval_quant(self, quant):
        """(var, start, end|None, step) with ints where the ends are whole."""
        var, start_e, end_e, step_e = quant
        start = self.ev(start_e)
        end = self.ev(end_e) if end_e is not None else None
        if step_e is not None:
            step = self.ev(step_e)
        elif end is None:
            step = 1                                # unbounded -> ascending
        else:
            step = 1 if end >= start else -1
        if isinstance(start, float) and start.is_integer():
            start = int(start)
        if isinstance(end, float) and end.is_integer():
            end = int(end)
        if isinstance(step, float) and step.is_integer():
            step = int(step)
        return var, start, end, step

    def quant_indices(self, quant):
        """Yield successive index values for a quantifier (guards infinity)."""
        var, i, end, step = self.eval_quant(quant)
        n = 0
        while True:
            if end is not None:
                if step > 0 and i > end:
                    break
                if step < 0 and i < end:
                    break
            yield var, i
            i += step
            n += 1
            if n > self.GUARD:
                raise RuntimeError("loop exceeded %d iterations" % self.GUARD)

    def do_for(self, st):
        q = st.quant
        if isinstance(q, tuple) and len(q) == 2 and q[0] == "compound":
            # advance all phrases together; stop when any range completes
            gens = [self.quant_indices(ph) for ph in q[1]]
            while True:
                try:
                    pairs = [next(g) for g in gens]
                except StopIteration:
                    break
                for var, i in pairs:
                    self.env[var] = i
                try:
                    self.exec_block(st.body)
                except ExitLoop:
                    break
                except LoopBack:
                    continue
            return
        for var, i in self.quant_indices(q):
            self.env[var] = i
            try:
                self.exec_block(st.body)
            except ExitLoop:
                break
            except LoopBack:
                continue

    def do_read(self, st):
        def read_item(item):
            if item[0] == "for":
                for var, i in self.quant_indices(item[1]):
                    self.env[var] = i
                    for sub in item[2]:
                        read_item(sub)
            else:
                self.assign_target(item[1], self.inp.read_number())
        for it in st.items:
            read_item(it)

    def do_print(self, st):
        values = []
        def collect(item):
            if item[0] == "for":
                for var, i in self.quant_indices(item[1]):
                    self.env[var] = i
                    for sub in item[2]:
                        collect(sub)
            else:
                values.append(self.ev(item[1]))
        for it in st.items:
            collect(it)
        fmt_ref = getattr(st, "fmt_ref", None)
        fmt_var = getattr(st, "fmt_var", None)
        fmt = st.fmt
        if fmt is None and fmt_ref is not None:
            fmt = self.prog.formats.get(fmt_ref)
        if fmt is None and fmt_var is not None:
            fmt = self.env.get(fmt_var)          # format held in a string variable
        if fmt is not None:
            self.out.write(format_by(fmt, values) + "\n")
        else:
            self.out.write(" ".join(standard_format(v) for v in values) + "\n")

    # ---- top-level driver ----
    def run(self):
        try:
            self.exec_block(self.prog.stmts)
        except StopProgram:
            return
        except Goto as g:
            raise RuntimeError(f"go to unknown label #{g.label}")


# --------------------------------------------------------------------------
# Output formatting
# --------------------------------------------------------------------------
def standard_format(v):
    if isinstance(v, str):
        return v
    if isinstance(v, frozenset):
        return "{" + ", ".join(str(n) for n in sorted(v)) + "}"
    if isinstance(v, bool):
        return "TRUE" if v else "FALSE"
    if isinstance(v, int):
        return str(v)
    # real: trim trailing zeros but keep it readable
    if v == int(v):
        return f"{v:.1f}"
    s = f"{v:.10g}"
    return s


FIELD_LETTERS = set("xXdDmMhHoObBsSeE")
FIELD_CHARS = FIELD_LETTERS | set(".+-")


def split_format(fmt):
    """Split a format into [('field', text) | ('lit', text)].

    A run of letters that contains any letter NOT usable in a field (e.g.
    the 'u' in 'sum', the 'n','r','g','y' in 'Energy') is a literal word.
    This is the plain-text stand-in for MADCAP's red (field) vs black
    (literal) coloring.  Everything not inside a field is literal text.
    """
    n = len(fmt)
    is_field = [False] * n
    # mark literal-word letters so their field-letters (e.g. 'm' in 'sum')
    # are not treated as fields
    forbidden = [False] * n
    for m in re.finditer(r"[A-Za-z]+", fmt):
        if any(ch not in FIELD_LETTERS for ch in m.group()):
            for k in range(m.start(), m.end()):
                forbidden[k] = True
    # a field = maximal run of FIELD_CHARS (not forbidden) containing >=1 letter
    i = 0
    while i < n:
        if not forbidden[i] and fmt[i] in FIELD_CHARS:
            j = i
            while j < n and not forbidden[j] and fmt[j] in FIELD_CHARS:
                j += 1
            if any(c in FIELD_LETTERS for c in fmt[i:j]):
                for k in range(i, j):
                    is_field[k] = True
            i = j
        else:
            i += 1
    parts = []
    i = 0
    while i < n:
        j = i
        while j < n and is_field[j] == is_field[i]:
            j += 1
        parts.append(("field" if is_field[i] else "lit", fmt[i:j]))
        i = j
    return parts


def format_field(field, value):
    if isinstance(value, str):
        return value                 # a string datum fills the field verbatim
    sign = ""
    body = field
    if body and body[0] in "+-s":
        sign = body[0]
        body = body[1:]
    if "." in body:
        intpart, frac = body.split(".", 1)
        ndec = len(frac)
        num = f"{abs(value):.{ndec}f}"
        ip, fp = num.split(".")
        ip = ip.rjust(len(intpart))
        s = ip + "." + fp
    else:
        # natural: integer-looking if value is whole
        if isinstance(value, float) and value.is_integer():
            s = str(int(value))
        elif isinstance(value, int):
            s = str(value)
        else:
            s = f"{value:.6g}"
        s = s.rjust(len(body)) if len(body) > len(s) else s
    if sign == "+":
        s = ("+" if value >= 0 else "-") + s
    elif sign == "-":
        s = ("-" if value < 0 else "") + s
    elif sign == "s":
        s = ("-" if value < 0 else " ") + s
    return s


def format_by(fmt, values):
    out = []
    vi = 0
    for kind, text in split_format(fmt):
        if kind == "field":
            if vi < len(values):
                out.append(format_field(text, values[vi]))
                vi += 1
            else:
                out.append(text)
        else:
            out.append(text)
    return "".join(out)


# --------------------------------------------------------------------------
# Two-dimensional displayed-formula blocks
# --------------------------------------------------------------------------
# A program may contain displayed (2-D) formulae delimited by lines that are
# exactly `{{{` and `}}}`. The text between is a grid in frontend.py's format
# (underscore division bars, super/subscripts a row above/below). Each block
# is linearized by the front end before the program is parsed, so 2-D and
# linear statements coexist. The indentation of the `{{{` line is kept, so a
# displayed formula can sit inside an indented control block.

def scan_arrays(src):
    """Array names declared by `subscript range ...` (so the front end can
    tell an index from a name modifier)."""
    arrays = set()
    for line in src.split("\n"):
        s = line.strip()
        low = s.lower()
        if low.startswith("subscript range"):
            rest = s[len("subscript range"):].lstrip(": ")
            for name in re.findall(r"[A-Za-z][A-Za-z0-9]*", rest):
                if name.lower() in ("to", "and"):
                    continue
                arrays.add(name)
    return arrays


def expand_2d_blocks(src, arrays=None):
    if "{{{" not in src:
        return src
    if _frontend is None:
        raise RuntimeError("2-D formula blocks require frontend.py on the path")
    if arrays is None:
        arrays = scan_arrays(src)
    lines = src.split("\n")
    out = []
    i = 0
    while i < len(lines):
        line = lines[i]
        if line.strip() == "{{{":
            indent = line[:len(line) - len(line.lstrip())]
            block = []
            i += 1
            while i < len(lines) and lines[i].strip() != "}}}":
                block.append(lines[i])
                i += 1
            i += 1                      # consume the closing }}}
            linear = _frontend.linearize("\n".join(block), arrays)
            out.append(indent + linear)
        else:
            out.append(line)
            i += 1
    return "\n".join(out)


# --------------------------------------------------------------------------
# Driver
# --------------------------------------------------------------------------
def run_source(src, input_text="", out=None):
    out = out or sys.stdout
    src = expand_2d_blocks(src)         # linearize any displayed-formula blocks
    lines = preprocess(src)
    prog = Parser(lines).parse_program()
    interp = Interp(prog, Input(input_text), out)
    interp.run()


def main():
    ap = argparse.ArgumentParser(description="MADCAP (linearized-markup) interpreter")
    ap.add_argument("program")
    ap.add_argument("--input", help="file of whitespace-separated input tokens")
    ap.add_argument("--input-string", help="literal input tokens")
    ap.add_argument("--emit-linear", action="store_true",
                    help="print the program with 2-D formula blocks expanded, then exit")
    args = ap.parse_args()
    with open(args.program) as f:
        src = f.read()
    if args.emit_linear:
        sys.stdout.write(expand_2d_blocks(src))
        return
    if args.input_string is not None:
        input_text = args.input_string
    elif args.input:
        with open(args.input) as f:
            input_text = f.read()
    else:
        input_text = sys.stdin.read() if not sys.stdin.isatty() else ""
    run_source(src, input_text)


if __name__ == "__main__":
    main()
