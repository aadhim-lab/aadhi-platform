"""Preview proxy service; never expose publicly or enable by default."""
import base64
import hmac
import re
import socketserver
import threading
import time
from .browser_proxy import handle_connect

def read_request(sock):
    deadline=time.monotonic()+5
    data=bytearray()
    while not data.endswith(b"\r\n\r\n"):
        remaining=deadline-time.monotonic()
        if len(data)>=8192 or remaining<=0:
            raise ValueError("Request limit")
        sock.settimeout(remaining)
        chunk=sock.recv(1)
        if not chunk:
            raise ValueError("Incomplete request")
        data.extend(chunk)
    lines=data.decode("ascii").split("\r\n")
    match=re.fullmatch(r"CONNECT ([A-Za-z0-9.-]+:443) HTTP/1\.[01]",lines[0])
    if not match:
        raise ValueError("Unsupported request")
    headers={}
    for line in lines[1:-2]:
        name,sep,value=line.partition(":")
        name=name.lower()
        if not sep or not re.fullmatch(r"[a-z0-9-]+",name) or name in headers or any(ord(c)<32 or ord(c)==127 for c in value):
            raise ValueError("Invalid header")
        headers[name]=value.strip()
    if "transfer-encoding" in headers or headers.get("content-length","0")!="0":
        raise ValueError("Request body forbidden")
    return match.group(1),headers.get("proxy-authorization","")

class ProxyServer(socketserver.ThreadingMixIn,socketserver.TCPServer):
    daemon_threads=True
    allow_reuse_address=True

    def __init__(self,port,token,handler=handle_connect):
        if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}",token):
            raise ValueError("Strong proxy token required")
        self.authorization=("Bearer "+token).encode("ascii")
        self.basic_authorization=b"Basic "+base64.b64encode(("aadhi:"+token).encode("ascii"))
        self.tunnel=handler
        self.slots=threading.BoundedSemaphore(8)
        super().__init__(("127.0.0.1",port),ProxyRequest)

    def process_request(self,request,address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request,address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self,request,address):
        try:
            super().process_request_thread(request,address)
        finally:
            self.slots.release()

class ProxyRequest(socketserver.BaseRequestHandler):
    def handle(self):
        try:
            authority,auth=read_request(self.request)
            provided=auth.encode("ascii")
            if not (hmac.compare_digest(provided,self.server.authorization) or hmac.compare_digest(provided,self.server.basic_authorization)):
                self.request.sendall(b"HTTP/1.1 407 Proxy Authentication Required\r\nProxy-Authenticate: Basic realm=\"AADHI\"\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
                return
            self.server.tunnel(self.request,authority)
        except (ValueError,OSError):
            return
