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
    return issues
