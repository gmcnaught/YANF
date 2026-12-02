"""Exceptions that map onto yanf's exit codes.

Exit codes are part of the command contract:
  0  ok
  1  expected failure: validation, gate or transition refused (readable reason)
  2  usage or environment error
"""


class YanfError(Exception):
    """Usage or environment problem (exit 2)."""

    exit_code = 2

    def __init__(self, message, code="error", ref=None):
        super().__init__(message)
        self.message = message
        self.code = code
        self.ref = ref

    def as_dict(self):
        d = {"code": self.code, "message": self.message}
        if self.ref:
            d["ref"] = self.ref
        return d


class YanfFail(YanfError):
    """Expected, readable refusal: validation, gate, transition (exit 1)."""

    exit_code = 1
