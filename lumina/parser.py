"""Recursive-descent parser for Lumina.

Precedence, lowest first: or, and, not, comparison, + -, * /, unary -, postfix.
"""

from typing import List, Optional, Tuple

from . import lumina_ast as ast
from .errors import LuminaError
from .tokeniser import Token, TokenKind as K

PRIMITIVE_TYPES = ("Num", "Str", "Bool", "Color", "Vec2", "Vec3")
COMPARE_OPS = {K.EQ_EQ: ast.BinOp.EQ, K.NOT_EQ: ast.BinOp.NOT_EQ, K.LESS: ast.BinOp.LT,
               K.GREATER: ast.BinOp.GT, K.LESS_EQ: ast.BinOp.LTEQ, K.GREATER_EQ: ast.BinOp.GTEQ}
ASSIGN_OPS = {K.EQ: ast.AssignOp.SET, K.PLUS_EQ: ast.AssignOp.PLUS_SET, K.MINUS_EQ: ast.AssignOp.MINUS_SET}


class Parser:
    def __init__(self, tokens: List[Token]):
        self.toks = tokens
        self.i = 0

    # -- helpers ---------------------------------------------------------
    def peek(self, k: int = 0) -> Token:
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def at(self, *kinds: K) -> bool:
        return self.peek().kind in kinds

    def advance(self) -> Token:
        t = self.peek()
        self.i += 1
        return t

    def fail(self, msg: str, tok: Optional[Token] = None):
        t = tok or self.peek()
        got = "end of input" if t.kind == K.EOF else f"'{t.text}'"
        raise LuminaError("Parse error", f"{t.pos}: {msg} (got {got})")

    def expect(self, kind: K, what: str) -> Token:
        if not self.at(kind):
            self.fail(f"expected {what}")
        return self.advance()

    def accept(self, kind: K) -> bool:
        if self.at(kind):
            self.i += 1
            return True
        return False

    # -- types -----------------------------------------------------------
    def type_expr(self) -> ast.TypeExpr:
        t = self.peek()
        if t.kind == K.IDENT and t.text in PRIMITIVE_TYPES:
            self.advance()
            base = ast.TPrim(t.text)
        elif self.accept(K.LBRACKET):
            base = ast.TArray(self.type_expr())
            self.expect(K.RBRACKET, "']'")
        elif self.accept(K.LPAREN):
            elems = [self.type_expr()]
            while self.accept(K.COMMA):
                elems.append(self.type_expr())
            self.expect(K.RPAREN, "')'")
            base = ast.TTuple(elems)
        else:
            self.fail("expected a type (Num, Str, Bool, Color, Vec2, Vec3, [T] or (T, T))")
        while self.at(K.LBRACKET) and self.peek(1).kind == K.RBRACKET:  # Num[] is the same as [Num]
            self.i += 2
            base = ast.TArray(base)
        return base

    # -- expressions -----------------------------------------------------
    def expr(self) -> ast.Expr:
        left = self.and_expr()
        while self.accept(K.OR):
            left = ast.Binop(ast.BinOp.OR, left, self.and_expr())
        return left

    def and_expr(self) -> ast.Expr:
        left = self.not_expr()
        while self.accept(K.AND):
            left = ast.Binop(ast.BinOp.AND, left, self.not_expr())
        return left

    def not_expr(self) -> ast.Expr:
        if self.accept(K.NOT):
            return ast.Unop(ast.UnOp.NOT, self.not_expr())
        return self.compare()

    def compare(self) -> ast.Expr:
        left = self.additive()
        while self.peek().kind in COMPARE_OPS:
            op = COMPARE_OPS[self.advance().kind]
            left = ast.Binop(op, left, self.additive())
        return left

    def additive(self) -> ast.Expr:
        left = self.term()
        while self.at(K.PLUS, K.MINUS):
            op = ast.BinOp.ADD if self.advance().kind == K.PLUS else ast.BinOp.SUB
            left = ast.Binop(op, left, self.term())
        return left

    def term(self) -> ast.Expr:
        left = self.unary()
        while self.at(K.STAR, K.SLASH):
            op = ast.BinOp.MUL if self.advance().kind == K.STAR else ast.BinOp.DIV
            left = ast.Binop(op, left, self.unary())
        return left

    def unary(self) -> ast.Expr:
        if self.accept(K.MINUS):
            return ast.Unop(ast.UnOp.NEG, self.unary())
        return self.postfix(self.primary())

    def suffixes(self) -> List[ast.AccessSuffix]:
        out: List[ast.AccessSuffix] = []
        while True:
            if self.accept(K.DOT):
                out.append(ast.Field(self.expect(K.IDENT, "a field name after '.'").text))
            elif self.accept(K.LBRACKET):
                out.append(ast.Index(self.expr()))
                self.expect(K.RBRACKET, "']'")
            else:
                return out

    def postfix(self, base: ast.Expr) -> ast.Expr:
        sfx = self.suffixes()
        return ast.Access(base, sfx) if sfx else base

    def primary(self) -> ast.Expr:
        t = self.advance()
        k = t.kind
        if k == K.NUMBER:
            return ast.Num(float(t.text))
        if k == K.TIME:
            secs = float(t.text[:-2]) / 1000.0 if t.text.endswith("ms") else float(t.text[:-1])
            return ast.Time(secs, t.text)
        if k == K.STRING:
            return ast.Str(t.text)
        if k == K.BOOL:
            return ast.Bool(t.text == "true")
        if k == K.COLOR:
            return ast.ColorLiteral(t.text)
        if k == K.IDENT:
            if self.at(K.LPAREN):
                return self.call(t.text, None)
            # `module.fn(...)` is a qualified call; `name.field` is handled by postfix
            if self.at(K.DOT) and self.peek(1).kind == K.IDENT and self.peek(2).kind == K.LPAREN:
                self.advance()
                fn = self.advance().text
                return self.call(fn, t.text)
            return ast.Ident(t.text)
        if k == K.LPAREN:
            first = self.expr()
            if self.accept(K.RPAREN):
                return first
            items = [first]
            while self.accept(K.COMMA):
                items.append(self.expr())
            self.expect(K.RPAREN, "',' or ')' in tuple")
            return ast.Tuple(items)
        if k == K.LBRACKET:
            elems = []
            while not self.at(K.RBRACKET):
                elems.append(self.expr())
                if not self.accept(K.COMMA):
                    break
            self.expect(K.RBRACKET, "',' or ']' in array")
            return ast.Array(elems)
        self.fail("expected an expression", t)

    def call(self, name: str, module: Optional[str]) -> ast.Call:
        self.expect(K.LPAREN, "'('")
        args: List[ast.CallArg] = []
        seen_named = False
        while not self.at(K.RPAREN):
            if self.at(K.IDENT) and self.peek(1).kind == K.EQ:
                arg_name = self.advance().text
                self.advance()
                args.append(ast.NameArg(arg_name, self.expr()))
                seen_named = True
            else:
                if seen_named:
                    self.fail("positional argument after a named argument")
                args.append(ast.PosArg(self.expr()))
            if not self.accept(K.COMMA):
                break
        self.expect(K.RPAREN, "',' or ')' in argument list")
        return ast.Call(name, args, module)

    # -- statements ------------------------------------------------------
    def block(self) -> List:
        self.expect(K.LBRACE, "'{'")
        stmts = []
        while not self.at(K.RBRACE):
            if self.at(K.EOF):
                self.fail("unclosed block, expected '}'")
            stmts.append(self.statement())
        self.advance()
        return stmts

    def statement(self):
        t = self.peek()
        if self.accept(K.LET):
            name = self.expect(K.IDENT, "a variable name").text
            ann = self.type_expr() if self.accept(K.COLON) else None
            self.expect(K.EQ, "'='")
            node = ast.Let(name, ann, self.expr())
        elif self.accept(K.DRAW):
            node = ast.Draw(self.expr())
        elif self.accept(K.RETURN):
            node = ast.Return(None if self.at(K.RBRACE) else self.expr())
        elif self.accept(K.IF):
            node = self.if_rest()
        elif self.accept(K.FOR):
            var = self.expect(K.IDENT, "a loop variable").text
            self.expect(K.IN, "'in'")
            iterable = self.expr()
            node = ast.For(var, iterable, self.block())
        else:
            node = self.assignment() or ast.ExprStmt(self.expr())
        node.line = t.pos.line
        return node

    def if_rest(self) -> ast.If:
        line = self.toks[self.i - 1].pos.line
        self.expect(K.LPAREN, "'(' after if")
        cond = self.expr()
        self.expect(K.RPAREN, "')'")
        then_body = self.block()
        else_body = None
        if self.accept(K.ELSE):
            if self.accept(K.IF):
                nested = self.if_rest()
                else_body = [nested]
            else:
                else_body = self.block()
        node = ast.If(cond, then_body, else_body)
        node.line = line
        return node

    def assignment(self) -> Optional[ast.Assign]:
        """Parse `name(.f|[i])* op expr` if that is what follows; else rewind."""
        if not self.at(K.IDENT):
            return None
        save = self.i
        name = self.advance().text
        try:
            sfx = self.suffixes()
        except LuminaError:
            self.i = save
            return None
        if self.peek().kind in ASSIGN_OPS:
            op = ASSIGN_OPS[self.advance().kind]
            return ast.Assign(ast.Accessor(name, sfx), op, self.expr())
        self.i = save
        return None

    # -- top level -------------------------------------------------------
    def top_level(self):
        t = self.peek()
        if self.accept(K.FN):
            name = self.expect(K.IDENT, "a function name").text
            self.expect(K.LPAREN, "'('")
            params: List[Tuple[str, Optional[ast.TypeExpr]]] = []
            while not self.at(K.RPAREN):
                pname = self.expect(K.IDENT, "a parameter name").text
                params.append((pname, self.type_expr() if self.accept(K.COLON) else None))
                if not self.accept(K.COMMA):
                    break
            self.expect(K.RPAREN, "',' or ')' after parameter")
            node = ast.FnDecl(name, params, self.block())
        elif self.accept(K.ON):
            trigger = self.expr()
            node = ast.EventBlock(trigger, self.block())
        elif self.accept(K.EVERY):
            interval = self.expr()
            node = ast.TimeBlock(interval, self.block())
        elif self.accept(K.LOOP):
            node = ast.LoopBlock(self.block())
        else:
            return self.statement()
        node.line = t.pos.line
        return node

    def program(self) -> ast.Program:
        imports = []
        while self.at(K.IMPORT):
            line = self.advance().pos.line
            name = self.expect(K.IDENT, "a module name").text
            self.expect(K.FROM, "'from'")
            imp = ast.Import(name, self.expect(K.STRING, "a file path string").text)
            imp.line = line
            imports.append(imp)
        config = []
        if self.accept(K.CONFIG):
            self.expect(K.LBRACE, "'{' after config")
            while not self.accept(K.RBRACE):
                key = self.expect(K.IDENT, "a config key or '}'")
                self.expect(K.EQ, "'='")
                config.append((key.text, self.expr()))
        items = []
        while not self.at(K.EOF):
            if self.at(K.CONFIG, K.IMPORT):
                self.fail("config and import must come at the top of the file")
            items.append(self.top_level())
        return ast.Program(imports, config, items)


def parse(tokens: List[Token]) -> ast.Program:
    return Parser(tokens).program()
