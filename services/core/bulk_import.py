"""Add many records at once from a list the customer already has: Excel, CSV, Google Sheets or Google Drive.

The first row with column names is found, each column is matched to a field of the chosen form or API
operation by its name, and every row is checked. Nothing is guessed: a row without a required value is
reported with its row number instead of being filled in, and the person can change the matching.
"""
import base64
import csv
import http.client
import io
import re
import zipfile
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlsplit
from xml.etree import ElementTree

from . import ai_sources
from .ai_sources import SourceError

MAX_ROWS = 1000
MAX_COLUMNS = 60
MAX_XML_BYTES = 60_000_000

# Words people use for the same thing. The first group that contains both names is a match.
SAME = [{"title", "name", "book", "item", "product"}, {"author", "writer"}, {"publisher", "publication"},
        {"qty", "quantity", "copies", "stock", "count", "units"}, {"phone", "mobile", "contact", "telephone", "whatsapp", "cell"},
        {"email", "mail"}, {"price", "rate", "cost", "amount", "mrp"}, {"category", "genre", "type", "group", "subject"},
        {"zip", "pin", "pincode", "postal"}, {"address", "street"}, {"company", "organisation", "organization", "business", "firm"},
        {"customer", "client"}, {"supplier", "vendor"}, {"code", "sku", "number", "no", "id"}, {"note", "notes", "remark", "remarks", "description", "details"},
        {"date", "on"}, {"year", "yr"}, {"isbn"}, {"shelf", "rack", "location"}]


# ---------------------------------------------------------------- reading the list

def _column_index(reference):
    letters = re.match(r"[A-Z]+", reference or "")
    if not letters:
        return None
    index = 0
    for letter in letters.group(0):
        index = index * 26 + ord(letter) - 64
    return index - 1


def _part(archive, name):
    info = archive.getinfo(name)
    if info.file_size > MAX_XML_BYTES:
        raise SourceError("This workbook is too large. Split it into smaller files.")
    data = archive.read(name)
    if b"<!DOCTYPE" in data[:2000] or b"<!ENTITY" in data[:2000]:
        raise SourceError("The file could not be read; save it again as .xlsx or .csv")
    return ElementTree.fromstring(data)


def _tag(element):
    return element.tag.rsplit("}", 1)[-1]


def _date_styles(archive):
    """The cell styles that show a number as a date."""
    if "xl/styles.xml" not in archive.namelist():
        return set()
    root = _part(archive, "xl/styles.xml")
    custom = {f.get("numFmtId"): f.get("formatCode") or "" for f in root.iter() if _tag(f) == "numFmt"}
    styles = set()
    for block in root:
        if _tag(block) == "cellXfs":
            for index, style in enumerate(block):
                number = style.get("numFmtId") or "0"
                code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", custom.get(number, "")).lower()
                if number in {str(n) for n in (*range(14, 18), 22)} or ("y" in code or ("d" in code and "m" in code)):
                    styles.add(str(index))
    return styles


def _xlsx_rows(data):
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = archive.namelist()
        shared = []
        if "xl/sharedStrings.xml" in names:
            shared = ["".join(t.text or "" for t in item.iter() if _tag(t) == "t") for item in _part(archive, "xl/sharedStrings.xml")]
        dates = _date_styles(archive)
        old_dates = "xl/workbook.xml" in names and any(_tag(e) == "workbookPr" and e.get("date1904") in ("1", "true") for e in _part(archive, "xl/workbook.xml"))
        start = datetime(1904, 1, 1) if old_dates else datetime(1899, 12, 30)
        sheets = sorted((n for n in names if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n)), key=lambda n: int(re.findall(r"\d+", n)[-1]))
        for name in sheets:
            rows = []
            for row in _part(archive, name).iter():
                if _tag(row) != "row":
                    continue
                cells = {}
                for position, cell in enumerate(c for c in row if _tag(c) == "c"):
                    index = _column_index(cell.get("r"))
                    index = position if index is None else index
                    value = next((v.text for v in cell if _tag(v) == "v"), None)
                    if cell.get("t") == "s" and value is not None and value.isdigit():
                        value = shared[int(value)] if int(value) < len(shared) else ""
                    elif cell.get("t") == "inlineStr":
                        value = "".join(t.text or "" for t in cell.iter() if _tag(t) == "t")
                    elif cell.get("t") == "b":
                        value = "Yes" if value == "1" else "No"
                    elif cell.get("t") == "e":
                        value = ""
                    elif value is not None and cell.get("t") in (None, "n"):
                        try:
                            number = float(value)
                            if cell.get("s") in dates:
                                moment = start + timedelta(days=number)
                                value = moment.strftime("%Y-%m-%d" if number == int(number) else "%Y-%m-%d %H:%M")
                            elif number == int(number) and abs(number) < 1e15:
                                value = str(int(number))
                        except (ValueError, OverflowError):
                            pass
                    if index < MAX_COLUMNS:
                        cells[index] = value or ""
                rows.append([cells.get(i, "") for i in range(max(cells) + 1)] if cells else [])
                if len(rows) > MAX_ROWS + 50:
                    break
            if any(any(str(c).strip() for c in r) for r in rows):
                return rows  # the first sheet that has something in it
    return []


def _csv_rows(data):
    for encoding in ("utf-8-sig", "utf-16" if data[:2] in (b"\xff\xfe", b"\xfe\xff") else "cp1252", "latin-1"):
        try:
            text = data.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if "\x00" in text[:4000]:
        raise SourceError("This file looks binary. Save the list as Excel (.xlsx) or CSV.")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max(",;\t|", key=first.count)
    rows = []
    for row in csv.reader(io.StringIO(text), delimiter=delimiter):
        rows.append(row[:MAX_COLUMNS])
        if len(rows) > MAX_ROWS + 50:
            break
    return rows


def table(name, data):
    """{"columns", "rows": [(row number in the file, {column: value})], "more"} from an Excel or CSV file."""
    ext = name.lower().rsplit(".", 1)[-1] if "." in name else ""
    try:
        if data[:4] == b"PK\x03\x04":
            rows = _xlsx_rows(data)
        elif data[:4] == b"\xd0\xcf\x11\xe0" or ext == "xls":
            raise SourceError("This is an old Excel file (.xls) or it has a password. Open it, save it as .xlsx without a password, and try again.")
        elif ext in ("csv", "tsv", "txt", ""):
            rows = _csv_rows(data)
        else:
            raise SourceError("Use an Excel file (.xlsx) or a CSV file.")
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError, csv.Error, RuntimeError):
        raise SourceError("The file could not be read; it may be damaged or password protected") from None
    rows = [[re.sub(r"\s+", " ", str(c)).strip() for c in row] for row in rows]
    # The heading row: the first row with at least half as many filled cells as the fullest of the first rows.
    widest = max((sum(bool(c) for c in r) for r in rows[:20]), default=0)
    if not widest:
        raise SourceError("The list is empty")
    top = next(i for i, r in enumerate(rows) if sum(bool(c) for c in r) * 2 >= widest)
    columns = []
    for index, title in enumerate(rows[top]):
        title = title[:80] or (f"Column {index + 1}" if any(index < len(r) and r[index] for r in rows[top + 1:]) else "")
        while title and title in columns:
            title += " (2)"
        columns.append(title)
    found = []
    for number, row in enumerate(rows[top + 1:], top + 2):
        record = {c: row[i][:500] for i, c in enumerate(columns) if c and i < len(row) and row[i]}
        if record:
            found.append((number, record))
    if not found:
        raise SourceError("The list has column names but no rows under them")
    return {"columns": [c for c in columns if c], "rows": found[:MAX_ROWS], "more": len(found) > MAX_ROWS}


SHARE_HELP = ("Google did not let Aadhi open this file. In Google, press Share and set General access to “Anyone with the link”, "
              "or download the file and upload it here.")


def _google_url(url):
    """(address to download from, is it a Google file) for a link copied from the browser."""
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    query = parse_qs(parts.query)
    if host == "docs.google.com":
        sheet = re.match(r"/spreadsheets/(?:u/\d+/)?d/([\w-]{20,})", parts.path)
        if not sheet:
            raise SourceError("This Google link is not a spreadsheet. Open the list in Google Sheets and copy that link.")
        gid = (query.get("gid") or re.findall(r"gid=(\d+)", parts.fragment) or [""])[0]
        return (f"https://docs.google.com/spreadsheets/d/{sheet.group(1)}/export?format=csv" + (f"&gid={gid}" if gid.isdigit() else "")), True
    if host == "drive.google.com":
        if "/folders/" in parts.path:
            raise SourceError("This link is a Google Drive folder. Open the file itself and copy its link.")
        file_id = re.search(r"/file/(?:u/\d+/)?d/([\w-]{20,})", parts.path)
        file_id = file_id.group(1) if file_id else (query.get("id") or [""])[0]
        if not re.fullmatch(r"[\w-]{20,}", file_id or ""):
            raise SourceError("This Google Drive link does not point to a file. Open the file and copy its link.")
        return f"https://drive.google.com/uc?export=download&id={file_id}", True
    return url, False


def fetch_link(url):
    """(file name, bytes) of a list shared by link. Goes through the public-address checks of ai_sources."""
    url = (url or "").strip()
    if not re.match(r"https://[^\s]+$", url) or len(url) > 2000:
        raise SourceError("Paste the full link to the list, starting with https://")
    address, google = _google_url(url)
    try:
        final, kind, body = ai_sources._get(address, timeout=25, accept="text/csv,application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,*/*")
    except SourceError as error:
        if google and re.search(r"HTTP (?:401|403|404|410)", str(error)):
            raise SourceError(SHARE_HELP) from None
        raise
    except (OSError, http.client.HTTPException):
        raise SourceError(f"{'Google' if google else 'The website with your list'} could not be reached. Try again in a minute, or upload the file.") from None
    if len(body) >= ai_sources.MAX_PAGE_BYTES:
        raise SourceError("This list is too large to read from a link. Download it and upload the file.")
    if "html" in kind.lower() or body.lstrip()[:15].lower().startswith((b"<!doctype", b"<html")):
        raise SourceError(SHARE_HELP if google else "This link opens a web page, not a list. Use a link to an Excel or CSV file, or upload it.")
    return ("list.xlsx" if body[:4] == b"PK\x03\x04" else "list.csv"), body


def read(name=None, data_base64=None, url=None):
    if url:
        return table(*fetch_link(url))
    try:
        data = base64.b64decode(data_base64 or "", validate=True)
    except ValueError:
        raise SourceError("The file could not be read") from None
    if not data:
        raise SourceError("Choose a file, or paste a link")
    if len(data) > ai_sources.MAX_FILE_BYTES:
        raise SourceError("Files can be up to 15 MB")
    return table(name or "list.csv", data)


# ---------------------------------------------------------------- matching columns to fields

def label_of(name, spec):
    """What the application calls a field, for people ("Book title" instead of book_title)."""
    return spec.get("title") or re.sub(r"\s*\(one of:.*", "", spec.get("description") or "").strip()[:80] or re.sub(r"[_\-\[\]]+", " ", name).strip().capitalize()


def _names(text):
    spaced = re.sub(r"([a-z])([A-Z])", r"\1 \2", str(text))
    words = re.findall(r"[a-z0-9]+", spaced.lower().replace("e-mail", "email"))
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in words]


_SAME = [{_names(word)[0] for word in group} for group in SAME]


def _score(column, name, spec):
    ours, best = _names(column), 0
    for theirs in (_names(label_of(name, spec)), _names(name)):
        if not ours or not theirs:
            continue
        if "".join(ours) == "".join(theirs):
            return 10
        a, b = set(ours), set(theirs)
        if a <= b or b <= a:
            best = max(best, 7 - 0.5 * abs(len(a) - len(b)))
        elif a & b:
            best = max(best, 3 * len(a & b) / len(a | b) + 1)
        # Different words for one thing count when the most telling word (the last) means the same.
        if any(ours[-1] in group and theirs[-1] in group for group in _SAME):
            best = max(best, 4 + len(a & b))
    return best


def match(columns, fields):
    """{field: column} by name, best matches first, each column used once."""
    scored = sorted(((-_score(c, name, spec), i, j) for i, c in enumerate(columns) for j, (name, spec) in enumerate(fields.items())))
    names, chosen, used = list(fields), {}, set()
    for score, i, j in scored:
        if -score < 3 or i in used or names[j] in chosen:
            continue
        chosen[names[j]] = columns[i]
        used.add(i)
    return {name: chosen[name] for name in names if name in chosen}


def labels(spec):
    """{what a list option is called: its value} for a field with fixed options."""
    values = [str(v) for v in spec.get("enum") or []]
    shown = spec.get("x-labels")
    if not shown:  # connections discovered before labels were kept: the first ones are in the description
        found = re.search(r"\(one of: (.*)\)$", spec.get("description") or "")
        shown = found.group(1).split(", ") if found else []
    pairs = {v.strip().lower(): v for v in values if v}
    if len(shown) == len(values) or (shown and len(values) > 12 and len(shown) == 12):
        pairs.update({str(s).strip().lower(): v for s, v in zip(shown, values) if v})
    return pairs


def rows_for(found, mapping, fields, required):
    """(records ready to add, problems) with the row number of each problem, never a made-up value."""
    from .agent_actions import _number
    records, problems = [], []
    options = {name: labels(fields[name]) for name in mapping if "enum" in fields[name]}
    for number, row in found["rows"]:
        record, wrong = {}, []
        for name, column in mapping.items():
            value = row.get(column, "")
            if value == "":
                continue
            label = label_of(name, fields[name])
            if name in options:
                if value.lower() not in options[name]:
                    wrong.append(f"{label} “{value[:40]}” is not one of the choices in the application")
                    continue
                value = options[name][value.lower()]
            elif fields[name].get("type") in ("integer", "number"):
                value = _number(value, fields[name]["type"])
                if value is None:
                    wrong.append(f"{label} is not a number")
                    continue
            record[name] = value
        missing = [label_of(r, fields.get(r, {})) for r in required if record.get(r) in (None, "")]
        if missing:
            wrong.insert(0, "missing " + ", ".join(missing))
        if missing or not record:
            problems.append({"row": number, "problem": "; ".join(wrong) or "nothing to add"})
            continue
        if wrong:
            problems.append({"row": number, "problem": "; ".join(wrong) + " (added without it)"})
        records.append(record)
    return records, problems


def preview(target, body):
    """What would be added from a list, for the person to check before anything is prepared."""
    found = read(body.get("name"), body.get("data_base64"), body.get("url"))
    fields, required = target["fields"], target["required"]
    mapping = body.get("mapping")
    if mapping is None:
        mapping = match(found["columns"], fields)
    else:
        mapping = {f: c for f, c in mapping.items() if f in fields and c in found["columns"]}
    records, problems = rows_for(found, mapping, fields, required)
    return {"columns": found["columns"], "mapping": mapping, "total": len(found["rows"]), "more": found["more"],
            "fields": [{"name": n, "label": label_of(n, s), "required": n in required} for n, s in fields.items()],
            "unused": [c for c in found["columns"] if c not in mapping.values()],
            "records": records, "problems": problems[:100], "problem_count": len(problems)}
