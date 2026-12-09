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


def inventory_reconciliation(task):
    """Compare item-level stock counts in a supplied inventory snapshot."""
    if not isinstance(task, str) or len(task) > 10000:
        raise ValueError("Invalid inventory input")
    records = json.loads(task)
    if not isinstance(records, list) or not 1 <= len(records) <= 100:
        raise ValueError("Supply 1 to 100 inventory records")
    seen = set()
    results = []
    for record in records:
        if not isinstance(record, dict) or set(record) != {"sku", "expected", "counted"}:
            raise ValueError("Each inventory record needs sku, expected and counted")
        sku = record["sku"]
        if not isinstance(sku, str) or not 1 <= len(sku.strip()) <= 100:
            raise ValueError("SKU must be a non-empty string up to 100 characters")
        sku = sku.strip()
        if sku in seen:
            raise ValueError("SKU must be unique within the inventory snapshot")
        seen.add(sku)
        expected, counted = record["expected"], record["counted"]
        if any(type(quantity) is not int or not 0 <= quantity <= 1_000_000_000
               for quantity in (expected, counted)):
            raise ValueError("Quantities must be whole numbers from 0 to 1000000000")
        difference = counted - expected
        results.append({
            "sku": sku, "expected": expected, "counted": counted,
            "difference": difference,
            "status": "shortage" if difference < 0 else "overage" if difference > 0 else "matched",
        })
    return {
        "scope": "inventory_reconciliation",
        "source": "supplied_records",
        "record_count": len(results),
        "counts": dict(sorted(Counter(row["status"] for row in results).items())),
        "records": results,
    }


def purchase_order_receipts(task):
    """Compare cumulative received and ordered quantities on distinct PO lines."""
    if not isinstance(task, str) or len(task) > 10000:
        raise ValueError("Invalid purchase-order input")
    lines = json.loads(task)
    if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
        raise ValueError("Supply 1 to 100 purchase-order lines")
    seen = set()
    results = []
    for record in lines:
        if not isinstance(record, dict) or set(record) != {"order", "line", "ordered", "received"}:
            raise ValueError("Each record needs order, line, ordered and received")
        order, line = record["order"], record["line"]
        if any(not isinstance(value, str) or not 1 <= len(value.strip()) <= 100 for value in (order, line)):
            raise ValueError("Order and line require non-empty identifiers")
        key = (order.strip(), line.strip())
        if key in seen:
            raise ValueError("Purchase-order lines must be unique")
        seen.add(key)
        ordered, received = record["ordered"], record["received"]
        if type(ordered) is not int or not 1 <= ordered <= 1_000_000_000:
            raise ValueError("Ordered quantity must be a positive whole number up to 1000000000")
        if type(received) is not int or not 0 <= received <= 1_000_000_000:
            raise ValueError("Received quantity must be a whole number from 0 to 1000000000")
        status = "over_received" if received > ordered else "complete" if received == ordered else "open"
        results.append({
            "order": key[0], "line": key[1], "ordered": ordered, "received": received,
            "outstanding": max(0, ordered - received),
            "excess": max(0, received - ordered),
            "status": status,
        })
    return {
        "scope": "purchase_order_receipts",
        "source": "supplied_records",
        "record_count": len(results),
        "counts": dict(sorted(Counter(row["status"] for row in results).items())),
        "records": results,
    }
