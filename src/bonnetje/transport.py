"""Delivering a rendered job to a physical printer."""

from __future__ import annotations

import socket

from escpos.exceptions import DeviceNotFoundError
from escpos.printer import Network

from .config import PrinterSettings
from .errors import PrinterError


class NetworkTransport:
    """Raw TCP (port 9100, "JetDirect") printing over WiFi / Ethernet."""

    def __init__(self, settings: PrinterSettings):
        self.settings = settings

    @property
    def address(self) -> str:
        return f"{self.settings.host}:{self.settings.port}"

    def send(self, data: bytes) -> None:
        printer = Network(self.settings.host, self.settings.port, timeout=self.settings.timeout)
        try:
            printer.open()
            printer._raw(data)
        except (DeviceNotFoundError, OSError) as exc:
            raise PrinterError(f"Could not print to {self.address}: {exc}") from exc
        finally:
            try:
                printer.close()
            except Exception:
                pass

    def check(self) -> None:
        """Raise PrinterError unless a TCP connection to the printer can be opened."""
        try:
            with socket.create_connection(
                (self.settings.host, self.settings.port), timeout=min(self.settings.timeout, 5)
            ):
                pass
        except OSError as exc:
            raise PrinterError(f"Printer at {self.address} is not reachable: {exc}") from exc
