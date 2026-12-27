"""Tokeniser for the Lumina language."""

from dataclasses import dataclass
from enum import Enum, auto
from typing import List

from .errors import LuminaError


class TokenKind(Enum):
    LET = auto()
    IMPORT = auto()
    FROM = auto()
    CONFIG = auto()
    LOOP = auto()
    DRAW = auto()
    IF = auto()
    ELSE = auto()
    FOR = auto()
    IN = auto()
    ON = auto()
    EVERY = auto()
    FN = auto()
    RETURN = auto()
    AND = auto()
    OR = auto()
    NOT = auto()
    NUMBER = auto()
    TIME = auto()
    STRING = auto()
    BOOL = auto()
    COLOR = auto()
    IDENT = auto()
    PLUS = auto()
    MINUS = auto()
    STAR = auto()
    SLASH = auto()
    EQ_EQ = auto()
    NOT_EQ = auto()
    LESS = auto()
    GREATER = auto()
    LESS_EQ = auto()
    GREATER_EQ = auto()
    EQ = auto()
    PLUS_EQ = auto()
    MINUS_EQ = auto()
    LPAREN = auto()
    RPAREN = auto()
    LBRACE = auto()
    RBRACE = auto()
    LBRACKET = auto()
    RBRACKET = auto()
    COMMA = auto()
    COLON = auto()
    DOT = auto()
    EOF = auto()


@dataclass
class Pos:
    line: int
    col: int

    def __str__(self):
        return f"line {self.line}, col {self.col}"


@dataclass
class Token:
    kind: TokenKind
    text: str
    pos: Pos


KEYWORDS = {
    "let": TokenKind.LET, "import": TokenKind.IMPORT, "from": TokenKind.FROM,
    "config": TokenKind.CONFIG, "loop": TokenKind.LOOP, "draw": TokenKind.DRAW,
    "if": TokenKind.IF, "else": TokenKind.ELSE, "for": TokenKind.FOR,
    "in": TokenKind.IN, "on": TokenKind.ON, "every": TokenKind.EVERY,
    "fn": TokenKind.FN, "return": TokenKind.RETURN, "and": TokenKind.AND,
    "or": TokenKind.OR, "not": TokenKind.NOT,
    "true": TokenKind.BOOL, "false": TokenKind.BOOL,
}

TWO_CHAR = {
    "+=": TokenKind.PLUS_EQ, "-=": TokenKind.MINUS_EQ, "==": TokenKind.EQ_EQ,
    "!=": TokenKind.NOT_EQ, "<=": TokenKind.LESS_EQ, ">=": TokenKind.GREATER_EQ,
}

ONE_CHAR = {
    "=": TokenKind.EQ, "+": TokenKind.PLUS, "-": TokenKind.MINUS, "*": TokenKind.STAR,
    "/": TokenKind.SLASH, "<": TokenKind.LESS, ">": TokenKind.GREATER, "!": TokenKind.NOT,
    "(": TokenKind.LPAREN, ")": TokenKind.RPAREN, "{": TokenKind.LBRACE,
    "}": TokenKind.RBRACE, "[": TokenKind.LBRACKET, "]": TokenKind.RBRACKET,
    ",": TokenKind.COMMA, ":": TokenKind.COLON, ".": TokenKind.DOT,
}

HEX = set("0123456789abcdefABCDEF")
ESCAPES = {'"': '"', "\\": "\\", "n": "\n", "t": "\t"}


def _ident_start(c: str) -> bool:
    return c.isascii() and (c.isalpha() or c == "_")


def _ident_char(c: str) -> bool:
    return c.isascii() and (c.isalnum() or c == "_")


def tokenise(src: str) -> List[Token]:
    """Split source text into tokens. Newlines are not significant."""
    tokens: List[Token] = []
    i, line, line_start, n = 0, 1, 0, len(src)

    def err(msg: str, at: int):
        raise LuminaError("Tokenization error", f"{msg} at {Pos(line, at - line_start + 1)}")

    while i < n:
        c, start = src[i], i
        pos = Pos(line, i - line_start + 1)

        if c == "\n":
            i += 1
            line, line_start = line + 1, i
        elif c in " \t\r":
            i += 1
        elif src.startswith("//", i):
            while i < n and src[i] != "\n":
                i += 1
        elif src[i:i + 2] in TWO_CHAR:
            tokens.append(Token(TWO_CHAR[src[i:i + 2]], src[i:i + 2], pos))
            i += 2
        elif c in ONE_CHAR:
            tokens.append(Token(ONE_CHAR[c], c, pos))
            i += 1
        elif c == "#":
            i += 1
            while i < n and src[i] in HEX:
                i += 1
            if i - start - 1 not in (6, 8) or (i < n and _ident_char(src[i])):
                err("Invalid color literal (use #rrggbb or #rrggbbaa)", start)
            tokens.append(Token(TokenKind.COLOR, src[start:i], pos))
        elif c == '"':
            i += 1
            chars = []
            while i < n and src[i] not in '"\n':
                if src[i] == "\\":
                    esc = src[i + 1] if i + 1 < n else ""
                    if esc not in ESCAPES:
                        err("Unknown escape in string (use \\\" \\\\ \\n or \\t)", i)
                    chars.append(ESCAPES[esc])
                    i += 2
                else:
                    chars.append(src[i])
                    i += 1
            if i >= n or src[i] != '"':
                err("Unterminated string", start)
            i += 1
            tokens.append(Token(TokenKind.STRING, "".join(chars), pos))
        elif _ident_start(c):
            while i < n and _ident_char(src[i]):
                i += 1
            word = src[start:i]
            tokens.append(Token(KEYWORDS.get(word, TokenKind.IDENT), word, pos))
        elif c.isascii() and c.isdigit():
            while i < n and src[i].isdigit():
                i += 1
            if i + 1 < n and src[i] == "." and src[i + 1].isdigit():
                i += 1
                while i < n and src[i].isdigit():
                    i += 1
            kind = TokenKind.NUMBER
            if src.startswith("ms", i):
                i, kind = i + 2, TokenKind.TIME
            elif i < n and src[i] == "s":
                i, kind = i + 1, TokenKind.TIME
            if i < n and _ident_char(src[i]):
                err(f"Invalid number '{src[start:i + 1]}'", start)
            tokens.append(Token(kind, src[start:i], pos))
        else:
            err(f"Unexpected character '{c}'", start)

    tokens.append(Token(TokenKind.EOF, "", Pos(line, i - line_start + 1)))
    return tokens


def print_token(t: Token) -> str:
    return f"{t.kind.name}({t.text!r}) [{t.pos}]"
