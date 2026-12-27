"""Error type shared by every compiler stage."""


class LuminaError(Exception):
    """A compile error: `kind` is the stage, e.g. "Parse error"."""

    def __init__(self, kind: str, message: str):
        self.kind = kind
        self.message = message
        super().__init__(f"{kind}: {message}")

    def pp(self) -> str:
        return f"[{self.kind}] {self.message}"
