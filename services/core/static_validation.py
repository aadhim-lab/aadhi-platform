"""Bounded structure checks for already validated source paths and sizes."""
import json
from html.parser import HTMLParser
from pathlib import PurePosixPath


def check_documents(files):
    for name, body in files.items():
        suffix = PurePosixPath(name).suffix
        if suffix == ".json":
            json.loads(body)
        elif suffix == ".html":
            parser = HTMLParser()
            parser.feed(body)
            parser.close()
