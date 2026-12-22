"""The Action Ring link: what a ring is told, and what happens without one."""
import json
import socket
import unittest

from dialpad_ring import RingLink, default_path


class FakeSocket:
    def __init__(self, fail_after=None):
        self.sent = []
        self.closed = False
        self.fail_after = fail_after

    def sendall(self, data):
        if self.fail_after is not None and len(self.sent) >= self.fail_after:
            raise BrokenPipeError()
        self.sent.append(json.loads(data.decode("utf-8")))

    def close(self):
        self.closed = True


def link(sock):
    return RingLink("/run/ring.sock", connect=lambda path: sock)


class RingLinkTest(unittest.TestCase):
    def test_socket_lives_in_the_runtime_directory(self):
        self.assertEqual(default_path({"XDG_RUNTIME_DIR": "/run/user/1000"}),
                         "/run/user/1000/dms-action-ring.sock")
        self.assertIsNone(default_path({}))

    def test_without_a_ring_the_link_stays_inactive(self):
        def refuse(path):
            raise ConnectionRefusedError()

        ring = RingLink("/run/ring.sock", connect=refuse)
        self.assertFalse(ring.open())
        self.assertFalse(ring.active)
        ring.touch(10, False)
        ring.lift()
        ring.close()

    def test_a_session_from_open_to_close(self):
        sock = FakeSocket()
        ring = link(sock)
        self.assertTrue(ring.open())
        ring.touch(42.04, False)
        ring.touch(0, True)
        ring.lift()
        ring.close()
        self.assertEqual(sock.sent, [
            {"type": "open", "dismiss": True},
            {"type": "touch", "angle": 42.0, "center": False},
            {"type": "touch", "angle": 0, "center": True},
            {"type": "lift"},
            {"type": "close"},
        ])
        self.assertTrue(sock.closed)
        self.assertFalse(ring.active)

    def test_only_movement_worth_a_message_is_sent(self):
        sock = FakeSocket()
        ring = link(sock)
        ring.open()
        ring.touch(359.8, False)
        ring.touch(0.3, False)   # half a degree across the top
        ring.touch(1.2, False)
        ring.touch(200, True)
        ring.touch(90, True)     # the centre has no direction
        self.assertEqual([message.get("angle") for message in sock.sent[1:]], [359.8, 1.2, 200])

    def test_lift_is_sent_once_and_only_after_a_touch(self):
        sock = FakeSocket()
        ring = link(sock)
        ring.open()
        ring.lift()
        ring.touch(10, False)
        ring.lift()
        ring.lift()
        self.assertEqual([message["type"] for message in sock.sent], ["open", "touch", "lift"])

    def test_a_ring_that_went_away_deactivates_the_link(self):
        sock = FakeSocket(fail_after=1)
        ring = link(sock)
        ring.open()
        ring.touch(10, False)
        self.assertFalse(ring.active)
        self.assertTrue(sock.closed)

    def test_open_again_reconnects(self):
        sockets = [FakeSocket(fail_after=1), FakeSocket()]
        ring = RingLink("/run/ring.sock", connect=lambda path: sockets.pop(0))
        ring.open()
        ring.touch(10, False)
        self.assertTrue(ring.open())
        self.assertTrue(ring.active)

    def test_dismiss_reply_can_arrive_in_several_reads(self):
        driver, peer = socket.socketpair()
        with driver, peer:
            ring = link(driver)
            self.assertTrue(ring.open())
            self.assertFalse(ring.dismiss_requested())
            peer.sendall(b'{"type":"other"}\n{"type":"dis')
            self.assertFalse(ring.dismiss_requested())
            peer.sendall(b'miss"}\n')
            self.assertTrue(ring.dismiss_requested())
            self.assertFalse(ring.dismiss_requested())
            ring.close()


if __name__ == "__main__":
    unittest.main()
