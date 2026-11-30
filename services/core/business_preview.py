"""Read-only business summaries for supplied fixture or sandbox data."""
import json
from collections import Counter

def summarize(task, *, kind, field):
    try:
        records = json.loads(task)
    except ValueError as error:
        raise ValueError("Expected a JSON array of business records") from error
    if not isinstance(records, list) or not 1 <= len(records) <= 100:
        raise ValueError("Supply 1 to 100 business records")
    ids = set()
    counts = Counter()
    for row in records:
        if not isinstance(row, dict) or set(row) != {"id", field}:
            raise ValueError(f"Each record needs id and {field}")
        identifier, value = row["id"], row[field]
        if any(not isinstance(item, str) or not 1 <= len(item.strip()) <= 100 for item in (identifier, value)):
            raise ValueError("Record fields must be non-empty strings up to 100 characters")
        if identifier in ids:
            raise ValueError("Record IDs must be unique")
        ids.add(identifier)
        counts[value.strip().lower()] += 1
    return {"scope": kind, "source": "supplied_records", "record_count": len(records),
            "counts": dict(sorted(counts.items()))}


def crm_preview(task):
    return summarize(task, kind="crm_pipeline_preview", field="stage")


def erp_preview(task):
    return summarize(task, kind="erp_purchase_order_preview", field="status")
