import socket
import unittest
from unittest.mock import Mock
from services.core.browser_proxy import tunnel_destination,handle_connect,relay

class BrowserProxyTests(unittest.TestCase):
    def test_authority(self):
        self.assertEqual(tunnel_destination("example.com:443"),"https://example.com:443")
        for value in ("example.com:80","user@example.com:443","example.com:443/path","[::1]:443","example.com:443\r\n"):
            with self.assertRaises(ValueError):
                tunnel_destination(value)

    def test_rejection(self):
        client=Mock()
        connector=Mock(side_effect=ValueError("restricted"))
        self.assertFalse(handle_connect(client,"localhost:443",connector))
        self.assertIn(b"403",client.sendall.call_args.args[0])

    def test_real_socket_relay(self):
        a,b=socket.socketpair()
        c,d=socket.socketpair()
        try:
            a.sendall(b"hello")
            self.assertEqual(relay(b,c,seconds=1,byte_limit=5),5)
            d.settimeout(1)
            self.assertEqual(d.recv(5),b"hello")
        finally:
            for sock in (a,b,c,d):
                sock.close()
