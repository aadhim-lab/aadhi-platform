"""Bounded structure checks for already validated source paths and sizes."""
import json
from html.parser import HTMLParser
from pathlib import PurePosixPath


def _check_document(name, body):
    suffix = PurePosixPath(name).suffix
    if suffix == ".json":
        json.loads(body)
    elif suffix == ".html":
        parser = HTMLParser()
        parser.feed(body)
        parser.close()


def check_documents(files):
    for name, body in files.items():
        _check_document(name, body)


class _References(HTMLParser):
    def __init__(self):
        super().__init__()
        self.references = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("src", "href"):
            value = attrs.get(key)
            if value and not (tag == "a" and key == "href"):
                self.references.append(value.strip())


def reference_issues(files):
    """Local files referenced by HTML must exist; remote resources are blocked when published."""
    issues = []
    for name, body in sorted(files.items()):
        if PurePosixPath(name).suffix != ".html":
            continue
        parser = _References()
        try:
            parser.feed(body)
            parser.close()
        except (ValueError, AssertionError, RecursionError):
            continue
        base = PurePosixPath(name).parent
        for ref in parser.references:
            lowered = ref.lower()
            if lowered.startswith(("data:", "#", "mailto:", "tel:", "javascript:")):
                continue
            if lowered.startswith(("http://", "https://", "//")):
                issues.append({"file": name, "message": "Loads a remote resource: " + ref[:120]})
                continue
            target = str(base.joinpath(ref.split("?")[0].split("#")[0].lstrip("./")))
            target = target[2:] if target.startswith("./") else target
            if target not in files:
                issues.append({"file": name, "message": "References a missing file: " + ref[:120]})
    if "index.html" in files and "<script" not in files["index.html"].lower() and any(n.endswith(".js") for n in files):
        issues.append({"file": "index.html", "message": "JavaScript files are not loaded by index.html"})
    return issues


def document_issues(files):
    issues = []
    for name, body in sorted(files.items()):
        try:
            _check_document(name, body)
        except json.JSONDecodeError as error:
            issues.append({"file": name, "message": "Invalid JSON",
                           "line": error.lineno, "column": error.colno})
        except (ValueError, AssertionError, RecursionError):
            issues.append({"file": name, "message": "Document could not be parsed"})
    return issues + reference_issues(files)
