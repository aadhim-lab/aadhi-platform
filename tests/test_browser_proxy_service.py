import base64
import socket
import threading
import unittest
from services.core.browser_proxy_service import ProxyServer

class ProxyServiceTests(unittest.TestCase):
    def test_authenticated_loopback_service(self):
        calls=[]
        token="a"*32
        def tunnel(sock,authority):
            calls.append(authority)
            sock.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        with ProxyServer(0,token,tunnel) as server:
            thread=threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                def request(payload):
                    with socket.create_connection(server.server_address,timeout=2) as client:
                        client.sendall(payload)
                        return client.recv(4096)
                self.assertIn(b"407",request(b"CONNECT example.com:443 HTTP/1.1\r\n\r\n"))
                self.assertEqual(calls,[])
                self.assertIn(b"200",request(("CONNECT example.com:443 HTTP/1.1\r\nProxy-Authorization: Bearer "+token+"\r\n\r\n").encode()))
                self.assertEqual(calls,["example.com:443"])
                basic=base64.b64encode(("aadhi:"+token).encode())
                self.assertIn(b"200",request(b"CONNECT example.com:443 HTTP/1.1\r\nProxy-Authorization: Basic "+basic+b"\r\n\r\n"))
                self.assertIn(b"407",request(b"CONNECT example.com:443 HTTP/1.1\r\nProxy-Authorization: Basic invalid\r\n\r\n"))
                self.assertEqual(calls,["example.com:443","example.com:443"])
                self.assertEqual(request(b"GET / HTTP/1.1\r\n\r\n"),b"")
            finally:
                server.shutdown()
                thread.join(2)

    def test_weak_token_rejected(self):
        with self.assertRaises(ValueError):
            ProxyServer(0,"short")
