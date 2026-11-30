"""Internal HTTPS tunnel handler. No listener or browser integration is enabled."""
import re
import select
import time
from .browser_egress import connect_public

def tunnel_destination(authority):
    if not isinstance(authority,str) or len(authority)>260 or not re.fullmatch(r"[A-Za-z0-9.-]+:443",authority):
        raise ValueError("Invalid CONNECT authority")
    return "https://"+authority

def relay(client,upstream,seconds=60,byte_limit=16*1024*1024):
    deadline=time.monotonic()+seconds
    transferred=0
    while transferred<byte_limit:
        remaining=deadline-time.monotonic()
        if remaining<=0:
            break
        readable,_,_=select.select([client,upstream],[],[],min(5,remaining))
        if not readable:
            break
        for source in readable:
            if transferred>=byte_limit or time.monotonic()>=deadline:
                return transferred
            target=upstream if source is client else client
            source.settimeout(min(5,max(0.001,deadline-time.monotonic())))
            data=source.recv(min(65536,byte_limit-transferred))
            if not data:
                return transferred
            target.settimeout(min(5,max(0.001,deadline-time.monotonic())))
            target.sendall(data)
            transferred+=len(data)
    return transferred

def handle_connect(client,authority,connector=connect_public):
    """Handle a parsed CONNECT request; caller authenticates and owns client socket."""
    try:
        upstream,_=connector(tunnel_destination(authority))
    except (ValueError,OSError):
        client.settimeout(5)
        client.sendall(b"HTTP/1.1 403 Forbidden\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        return False
    try:
        client.settimeout(5)
        client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
        relay(client,upstream)
        return True
    finally:
        upstream.close()
