"""Destination policy primitive, not a network firewall or browser proxy."""
import ipaddress
import socket
from urllib.parse import urlsplit

def public_destination(url, resolver=socket.getaddrinfo):
    """Return validated numeric endpoints; callers must connect to these, not re-resolve."""
    if not isinstance(url,str) or not 1<=len(url)<=4096 or any(ord(c)<=32 or ord(c)==127 for c in url) or "\\" in url:
        raise ValueError("Invalid destination")
    parsed=urlsplit(url)
    if parsed.scheme not in ("http","https") or not parsed.hostname or parsed.username is not None or parsed.password is not None:
        raise ValueError("Unsupported destination")
    port=parsed.port if parsed.port is not None else (443 if parsed.scheme=="https" else 80)
    if port!=(443 if parsed.scheme=="https" else 80):
        raise ValueError("Unsupported port")
    host=parsed.hostname
    if "%" in host or host.rstrip(".").lower().endswith((".localhost",".local",".internal")) or host.rstrip(".").lower() in ("localhost","metadata"):
        raise ValueError("Restricted host")
    answers=resolver(host,port,type=socket.SOCK_STREAM)
    endpoints=set()
    for family,_,_,_,address in answers:
        if family not in (socket.AF_INET,socket.AF_INET6):
            raise ValueError("Unsupported address family")
        ip=ipaddress.ip_address(address[0])
        # IPv6 disabled until the runtime has independently verified IPv6 egress: public IPv6 answers are
        # skipped (dual-stack sites such as those behind Cloudflare stay reachable over IPv4), others refused.
        if family==socket.AF_INET6 and ip.is_global and not (ip.is_multicast or ip.is_reserved or ip.is_link_local or ip.ipv4_mapped or ip.sixtofour or ip.teredo):
            continue
        if family!=socket.AF_INET or ip.version!=4 or not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_unspecified:
            raise ValueError("Restricted address")
        endpoints.add(str(ip))
    if not endpoints:
        raise ValueError("No public endpoints")
    return {"host":host,"port":port,"addresses":sorted(endpoints)}

def connect_public(url, resolver=socket.getaddrinfo, socket_factory=socket.socket):
    """Connect only to a validated numeric IPv4 address; caller owns the socket."""
    destination=public_destination(url,resolver)
    last_error=None
    for address in destination["addresses"][:4]:
        sock=socket_factory(socket.AF_INET,socket.SOCK_STREAM)
        try:
            sock.settimeout(5)
            sock.connect((address,destination["port"]))
            if sock.getpeername()[0]!=address:
                raise OSError("Unexpected peer")
            return sock,destination
        except OSError as exc:
            last_error=exc
            sock.close()
        except BaseException:
            sock.close()
            raise
    raise OSError("Public connection failed") from last_error
