"""Run only in an isolated build environment. Never execute generated JavaScript."""
from runpy import run_path
from pathlib import Path

check_documents = run_path("/static_validation.py")["check_documents"]

def main():
    root=Path("/input")
    files=list(root.rglob("*"))
    if len(files)>100 or any(p.is_symlink() for p in files):
        raise ValueError("Invalid artifact tree")
    if not (root/"index.html").is_file():
        raise ValueError("Missing index.html")
    total=0
    documents={}
    for p in files:
        if p.is_dir():
            continue
        if not p.is_file() or p.suffix not in (".html",".css",".js",".json"):
            raise ValueError("Unsupported artifact")
        total+=p.stat().st_size
        if total>500000:
            raise ValueError("Artifact too large")
        documents[str(p.relative_to(root))]=p.read_text(encoding="utf-8")
    check_documents(documents)
    print("Static structure checked; not a security or functional certification")

if __name__=="__main__":
    main()
