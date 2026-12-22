"""Shared test helpers. All tests run offline: no Apify, no Claude, no network."""
import socket, sys, tempfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def tempdir(test):
    """A temp dir removed when the test finishes."""
    d = tempfile.TemporaryDirectory()
    test.addCleanup(d.cleanup)
    return Path(d.name)


class NoNetwork:
    """Record + refuse every outgoing TCP connection (except to 127.0.0.1 test servers if allowed)."""

    def __init__(self, allow_loopback=False):
        self.calls = []
        self.allow_loopback = allow_loopback
        self._real = socket.create_connection

    def _fake(self, address, *a, **k):
        self.calls.append(address)
        if self.allow_loopback and address[0] in ("127.0.0.1", "localhost"):
            return self._real(address, *a, **k)
        raise OSError(f"network disabled in tests: {address}")

    def __enter__(self):
        self._p = mock.patch("socket.create_connection", self._fake)
        self._p.start()
        return self

    def __exit__(self, *exc):
        self._p.stop()
