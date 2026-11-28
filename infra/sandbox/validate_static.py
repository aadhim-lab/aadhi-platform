"""Run only in an isolated build environment. Never execute generated JavaScript."""
import json
import sys
from pathlib import Path
from html.parser import HTMLParser

def main():
    root=Path("/input")
    files=list(root.rglob("*"))
    if len(files)>100 or any(p.is_symlink() for p in files):
        raise ValueError("Invalid artifact tree")
    if not (root/"index.html").is_file():
        raise ValueError("Missing index.html")
    total=0
    for p in files:
        if p.is_dir():
            continue
        if not p.is_file() or p.suffix not in (".html",".css",".js",".json"):
            raise ValueError("Unsupported artifact")
        total+=p.stat().st_size
        if total>500000:
            raise ValueError("Artifact too large")
        body=p.read_text(encoding="utf-8")
        if p.suffix==".json":
            json.loads(body)
        if p.suffix==".html":
            parser=HTMLParser()
            parser.feed(body)
            parser.close()
    print("Static structure checked; not a security or functional certification")

if __name__=="__main__":
    main()
