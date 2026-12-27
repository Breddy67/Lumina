"""Lumina's type system. Every type compares by value."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Typ:
    def __str__(self) -> str:
        return type(self).__name__[1:]


@dataclass(frozen=True)
class TNum(Typ):
    pass


@dataclass(frozen=True)
class TBool(Typ):
    pass


@dataclass(frozen=True)
class TStr(Typ):
    pass


@dataclass(frozen=True)
class TColor(Typ):
    pass


@dataclass(frozen=True)
class TTexture(Typ):
    pass


@dataclass(frozen=True)
class TVec(Typ):
    """Vec2 or Vec3: a tuple of 2 or 3 numbers."""
    n: int

    def __str__(self) -> str:
        return f"Vec{self.n}"


@dataclass(frozen=True)
class TArray(Typ):
    elem: Typ

    def __str__(self) -> str:
        return f"[{self.elem}]"


@dataclass(frozen=True)
class TVoid(Typ):
    def __str__(self) -> str:
        return "nothing"


@dataclass(frozen=True)
class TAny(Typ):
    """Unknown: produced after an error so one mistake reports once."""
    def __str__(self) -> str:
        return "unknown"


NUM, BOOL, STR, COLOR, TEXTURE = TNum(), TBool(), TStr(), TColor(), TTexture()
VEC2, VEC3, VOID, ANY = TVec(2), TVec(3), TVoid(), TAny()
ARRAY_ELEMS = (NUM, VEC2, VEC3)


def compatible(actual: Typ, expected: Typ) -> bool:
    if isinstance(actual, TAny) or isinstance(expected, TAny):
        return True
    if isinstance(actual, TArray) and isinstance(expected, TArray):
        return compatible(actual.elem, expected.elem)
    return actual == expected
