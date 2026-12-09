"""The DialPad as an input provider of an Action Ring.

An Action Ring (the dms-action-ring shell plugin) owns the menu, the
functions and their actions; a provider only says when the ring is wanted and
where the finger is. Messages are JSON objects, one per line, on a Unix
stream socket the ring listens on:

    {"type": "open"}                               the DialPad was switched on
    {"type": "touch", "angle": 42.0, "center": false}
                                                   clockwise degrees from the top
    {"type": "lift"}                               the finger left the dial
    {"type": "close"}                              the DialPad was switched off

Without a listening ring the link stays inactive and the driver interprets
the layout itself. This module opens no device and imports no driver state.
"""
from __future__ import annotations

import json
import os
import socket

SOCKET_NAME = "dms-action-ring.sock"
# A ring that does not read must not stall the touchpad thread.
SEND_TIMEOUT = 0.05
# Finger movement below this is not worth a message.
ANGLE_STEP = 1.0


def default_path(environ=os.environ) -> str | None:
    runtime = environ.get("XDG_RUNTIME_DIR")
    return os.path.join(runtime, SOCKET_NAME) if runtime else None


class RingLink:
    """One connection to the ring; ``active`` while it accepted ``open``."""

    def __init__(self, path: str | None = None, connect=None):
        self.path = path if path is not None else default_path()
        self._connect = connect or self._unix_connect
        self._sock = None
        self._touch = None

    @property
    def active(self) -> bool:
        return self._sock is not None

    @staticmethod
    def _unix_connect(path):
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(SEND_TIMEOUT)
            sock.connect(path)
        except OSError:
            sock.close()
            raise
        return sock

    def _send(self, message) -> bool:
        if self._sock is None:
            return False
        try:
            self._sock.sendall((json.dumps(message) + "\n").encode("utf-8"))
            return True
        except OSError:
            self._drop()
            return False

    def _drop(self):
        sock, self._sock, self._touch = self._sock, None, None
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def open(self) -> bool:
        """Connect if needed and ask for the ring; False when there is none."""
        if self._sock is None:
            if not self.path:
                return False
            try:
                self._sock = self._connect(self.path)
            except OSError:
                return False
        self._touch = None
        return self._send({"type": "open"})

    def touch(self, angle: float, center: bool) -> None:
        center = bool(center)
        if self._touch is not None:
            last_angle, last_center = self._touch
            moved = abs((angle - last_angle + 180) % 360 - 180)
            if center == last_center and (center or moved < ANGLE_STEP):
                return
        if self._send({"type": "touch", "angle": round(angle, 1), "center": center}):
            self._touch = (angle, center)

    def lift(self) -> None:
        if self._touch is not None:
            self._touch = None
            self._send({"type": "lift"})

    def close(self) -> None:
        if self._sock is not None:
            self._send({"type": "close"})
            self._drop()
