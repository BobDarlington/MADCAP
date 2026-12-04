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
    | (?P<LE><=) | (?P<GE>>=) | (?P<NE>!=|/=)
    | (?P<NAME>[A-Za-z][A-Za-z0-9]*)
    | (?P<OP>[_^+\-*/=<>|{}(),:~])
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
        # a single name, number, or (expr)
        if self.at("OP", "("):
            self.next()
            e = self.additive()
            self.eat("OP", ")")
            return e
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
    """Parse 'expr REL expr' | 'expr in setexpr' | with and/or chaining."""
    p = EParser(toks)

    def one():
        left = p.additive()
        t = p.peek()
        if t and t.kind == "NAME" and t.val == "in":
            p.next()
            right = p.additive()
            return Cond("in", left=left, right=right)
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
    def __init__(self, stmts, procs):
        self.stmts = stmts
        self.procs = procs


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


class Parser:
    def __init__(self, lines):
        self.lines = lines
        self.i = 0
        self.procs = {}

    def parse_program(self):
        stmts = self.parse_block(0)
        return Program(stmts, self.procs)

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
        kw = first.val if first.kind == "NAME" else None

        def attach_block_or_inline(stmt, rest):
            # rest = tokens after the control keyword's ':' (inline body) or None
            if rest:
                stmt.body = [self.parse_inline(rest)]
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
            stmt = Stmt("if", cond=parse_condition(head), negate=(kw == "unless"))
            stmt.label = ln.label
            attach_block_or_inline(stmt, tail)
            return stmt

        # non-control statements -----------------------------------------
        stmt = self.parse_simple(toks)
        if stmt is not None:
            stmt.label = ln.label
        return stmt

    def parse_inline(self, toks):
        # a statement written inline after ':' — may itself be simple or 'for'
        if toks and toks[0].kind == "NAME" and toks[0].val == "for":
            quant = toks[1:]
            head, tail = split_top(quant, ":")
            stmt = Stmt("for", quant=self.parse_quant(head))
            stmt.body = [self.parse_inline(tail)] if tail else []
            return stmt
        return self.parse_simple(toks)

    def parse_quant(self, toks):
        # V = a to b     (the only quantifier form the examples use)
        p = EParser(toks)
        var = p.eat("NAME").val
        p.eat("OP", "=")
        # start expression up to 'to'
        # find 'to'
        rest = toks[p.i:]
        # split at NAME 'to'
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
        if idx is None:
            raise SyntaxError("for-quantifier needs 'to'")
        start_toks = rest[:idx]
        end_toks = rest[idx + 1:]
        start = EParser(start_toks).additive()
        end = EParser(end_toks).additive()
        return (var, start, end)

    def parse_simple(self, toks):
        first = toks[0]
        kw = first.val if first.kind == "NAME" else None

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

        if kw == "subscript" and len(toks) > 1 and toks[1].val == "range":
            return Stmt("subscript_range")   # parsed & ignored (bounds not enforced)

        if kw == "exit":
            # exit from loop
            return Stmt("exit_loop")
        if kw == "loop":
            return Stmt("loop_back")

        # procedure call as a statement:  name(args)
        if first.kind == "NAME" and len(toks) >= 2 and toks[1].kind == "OP" and toks[1].val == "(":
            # but could be assignment lvalue? no: assignment has '=' at depth0
            head, tail = split_top(toks, "=")
            if tail is None:
                e = EParser(toks).parse()
                return Stmt("expr", expr=e)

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
        # read [by "fmt"] : items     /    print [by "fmt"] : items
        fmt = None
        rest = toks[1:]
        if rest and rest[0].kind == "NAME" and rest[0].val == "by":
            fmt = rest[1].val
            rest = rest[2:]
        # drop leading ':'
        if rest and rest[0].kind == "OP" and rest[0].val == ":":
            rest = rest[1:]
        items = self.parse_io_items(rest)
        return Stmt(kind, fmt=fmt, items=items)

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
        self.env = {}
        self.arrays = {}         # name -> dict(index -> value)
        self.inp = inp
        self.out = out

    # ---- expression evaluation ----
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
            idx = int(self.ev(e.index))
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
        if c.kind == "in":
            x = int(self.ev(c.left))
            s = self.ev(c.right)
            s = s if isinstance(s, frozenset) else self._as_set(s)
            return x in s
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
            idx = int(self.ev(tgt.index))
            self.arrays.setdefault(tgt.name, {})[idx] = value
        elif isinstance(tgt, Call):
            # procedure result assignment:  fact(k) = P
            self.env["__result__"] = value
            self._result = value
        else:
            raise RuntimeError(f"bad assignment target {tgt}")

    def exec_block(self, block):
        for st in block:
            self.exec_stmt(st)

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
        elif k == "subscript_range":
            pass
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
        else:
            raise RuntimeError(f"cannot execute {k}")

    def do_for(self, st):
        var, start_e, end_e = st.quant
        start = self.ev(start_e)
        end = self.ev(end_e)
        step = 1 if end >= start else -1
        # integer loop indices when both ends are whole
        i = start
        # normalise to int when possible
        if float(start).is_integer() and float(end).is_integer():
            i = int(start); end = int(end)
        while (step > 0 and i <= end) or (step < 0 and i >= end):
            self.env[var] = i
            try:
                self.exec_block(st.body)
            except ExitLoop:
                break
            except LoopBack:
                pass
            i += step

    def do_read(self, st):
        def read_item(item):
            tag = item[0]
            if tag == "for":
                var, s_e, e_e = item[1]
                s = int(self.ev(s_e)); e = int(self.ev(e_e))
                step = 1 if e >= s else -1
                i = s
                while (step > 0 and i <= e) or (step < 0 and i >= e):
                    self.env[var] = i
                    for sub in item[2]:
                        read_item(sub)
                    i += step
            else:
                tgt = item[1]
                val = self.inp.read_number()
                self.assign_target(tgt, val)
        for it in st.items:
            read_item(it)

    def do_print(self, st):
        values = []
        def collect(item):
            tag = item[0]
            if tag == "for":
                var, s_e, e_e = item[1]
                s = int(self.ev(s_e)); e = int(self.ev(e_e))
                step = 1 if e >= s else -1
                i = s
                while (step > 0 and i <= e) or (step < 0 and i >= e):
                    self.env[var] = i
                    for sub in item[2]:
                        collect(sub)
                    i += step
            else:
                values.append(self.ev(item[1]))
        for it in st.items:
            collect(it)
        if st.fmt is not None:
            self.out.write(format_by(st.fmt, values) + "\n")
        else:
            self.out.write(" ".join(standard_format(v) for v in values) + "\n")

    # ---- top-level driver with goto support ----
    def run(self):
        stmts = self.prog.stmts
        # map top-level labels -> index
        labels = {}
        for idx, s in enumerate(stmts):
            if s.label is not None:
                labels[s.label] = idx
        pc = 0
        try:
            while pc < len(stmts):
                try:
                    self.exec_stmt(stmts[pc])
                    pc += 1
                except Goto as g:
                    if g.label in labels:
                        pc = labels[g.label]
                    else:
                        raise RuntimeError(f"goto to unknown/nested label #{g.label}")
        except StopProgram:
            return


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
