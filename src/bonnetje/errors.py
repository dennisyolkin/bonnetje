"""Exceptions raised by the core; presentation layers translate them for the user."""


class BonnetjeError(Exception):
    """Base class for expected, user-facing errors."""


class BlockError(BonnetjeError, ValueError):
    """A single block could not be rendered (bad barcode data, too wide, ...)."""

    def __init__(self, index: int, message: str):
        super().__init__(f"Block {index + 1}: {message}")
        self.index = index
        self.message = message


class PrinterError(BonnetjeError):
    """The printer could not be reached or the job could not be sent."""


class NotFoundError(BonnetjeError, KeyError):
    def __str__(self) -> str:  # KeyError quotes its message otherwise
        return str(self.args[0]) if self.args else "Not found"
