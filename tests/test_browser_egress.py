import socket
import unittest
from services.core.browser_egress import public_destination

def resolver(*ips):
    return lambda host,port,**kwargs: [(socket.AF_INET6 if ":" in ip else socket.AF_INET,socket.SOCK_STREAM,6,"",(ip,port)) for ip in ips]

class BrowserEgressTests(unittest.TestCase):
    def test_public_endpoints(self):
        self.assertEqual(public_destination("https://example.com",resolver("93.184.215.14"))["addresses"],["93.184.215.14"])

    def test_restricted_addresses(self):
        for ip in ("127.0.0.1","10.0.0.1","169.254.169.254","100.64.0.1","192.168.1.1","224.0.0.1","0.0.0.0","::1","::ffff:127.0.0.1","2606:4700::1111"):
            with self.subTest(ip=ip),self.assertRaises(ValueError):
                public_destination("https://example.com",resolver(ip))

    def test_dual_stack_uses_ipv4_only(self):
        self.assertEqual(public_destination("https://example.com",resolver("2606:4700::6810:1","104.16.1.1"))["addresses"],["104.16.1.1"])
        with self.assertRaises(ValueError):
            public_destination("https://example.com",resolver("2606:4700::6810:1","::1","104.16.1.1"))

    def test_mixed_dns_fails_closed(self):
        with self.assertRaises(ValueError):
            public_destination("https://example.com",resolver("93.184.215.14","127.0.0.1"))

    def test_invalid_urls_never_resolve(self):
        def forbidden(*args,**kwargs):
            self.fail("Unexpected DNS lookup")
        for url in ("file:///etc/passwd","https://user@example.com","http://localhost","https://example.com:8080","https://host.internal","https://example.com\\@localhost"):
            with self.subTest(url=url),self.assertRaises(ValueError):
                public_destination(url,forbidden)

    def test_pinned_connection(self):
        from unittest.mock import Mock
        from services.core.browser_egress import connect_public
        sock=Mock()
        sock.getpeername.return_value=("93.184.215.14",443)
        factory=Mock(return_value=sock)
        lookup=Mock(side_effect=resolver("93.184.215.14"))
        result,destination=connect_public("https://example.com",lookup,factory)
        self.assertIs(result,sock)
        lookup.assert_called_once()
        sock.connect.assert_called_once_with(("93.184.215.14",443))
        sock.close.assert_not_called()

    def test_restricted_connection_never_opens_socket(self):
        from unittest.mock import Mock
        from services.core.browser_egress import connect_public
        factory=Mock()
        with self.assertRaises(ValueError):
            connect_public("https://example.com",resolver("127.0.0.1"),factory)
        factory.assert_not_called()

    def test_peer_mismatch_closes_socket(self):
        from unittest.mock import Mock
        from services.core.browser_egress import connect_public
        sock=Mock()
        sock.getpeername.return_value=("127.0.0.1",443)
        with self.assertRaises(OSError):
            connect_public("https://example.com",resolver("93.184.215.14"),Mock(return_value=sock))
        sock.close.assert_called_once()
