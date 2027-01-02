"""Synthetic sample company for ERP agent demonstrations. Clearly labelled; not customer data."""
from datetime import date, timedelta

COMPANY = "Shakti Precision Components (sample data)"

VENDORS = [
    ("V-101", "Deccan Steel Traders", "Raw material", 45),
    ("V-102", "Coimbatore Bearings Co.", "Components", 30),
    ("V-103", "Western Polymers", "Raw material", 30),
    ("V-104", "Sri Lakshmi Packaging", "Packaging", 15),
    ("V-105", "Pune Fasteners", "Components", 30),
    ("V-106", "Bharat Electrical Supplies", "Electrical", 45),
    ("V-107", "Kaveri Lubricants", "Consumables", 30),
    ("V-108", "Nashik Castings", "Raw material", 60),
]

# sku, description, category, unit, unit_cost, on_hand, counted, reorder_point, reorder_qty, lead_time, vendor
ITEMS = [
    ("RM-STL-001", "MS round bar 25 mm", "Raw material", "kg", 68.5, 4200, 4150, 3000, 5000, 10, "V-101"),
    ("RM-STL-002", "EN8 steel bar 40 mm", "Raw material", "kg", 92.0, 850, 850, 1200, 3000, 12, "V-101"),
    ("RM-ALU-003", "Aluminium billet 6061", "Raw material", "kg", 245.0, 600, 560, 500, 1500, 14, "V-108"),
    ("RM-CST-004", "Grey iron casting housing", "Raw material", "nos", 1180.0, 0, 0, 120, 400, 21, "V-108"),
    ("RM-PLY-005", "Nylon 66 granules", "Raw material", "kg", 310.0, 380, 380, 400, 1000, 9, "V-103"),
    ("CP-BRG-006", "Deep groove bearing 6204", "Components", "nos", 86.0, 2400, 2310, 1500, 4000, 7, "V-102"),
    ("CP-BRG-007", "Taper roller bearing 30205", "Components", "nos", 215.0, 340, 340, 600, 1200, 10, "V-102"),
    ("CP-FST-008", "Hex bolt M10 x 40 (box of 100)", "Components", "box", 540.0, 95, 95, 80, 200, 5, "V-105"),
    ("CP-FST-009", "Spring washer M10 (box of 500)", "Components", "box", 380.0, 60, 48, 40, 120, 5, "V-105"),
    ("CP-SEL-010", "Oil seal 35 x 52 x 7", "Components", "nos", 42.0, 3100, 3100, 2000, 5000, 8, "V-102"),
    ("EL-MTR-011", "1 HP induction motor", "Electrical", "nos", 7450.0, 22, 22, 30, 60, 18, "V-106"),
    ("EL-CBL-012", "Copper cable 2.5 sq mm (90 m)", "Electrical", "roll", 3150.0, 14, 14, 10, 40, 6, "V-106"),
    ("EL-SWT-013", "Limit switch IP65", "Electrical", "nos", 640.0, 0, 0, 50, 150, 12, "V-106"),
    ("PK-BOX-014", "5-ply corrugated box 600 x 400", "Packaging", "nos", 48.0, 5200, 5200, 3000, 8000, 4, "V-104"),
    ("PK-STR-015", "PP strapping roll", "Packaging", "roll", 920.0, 18, 18, 25, 60, 4, "V-104"),
    ("PK-PLT-016", "Heat-treated wooden pallet", "Packaging", "nos", 780.0, 140, 128, 100, 250, 6, "V-104"),
    ("CN-OIL-017", "Hydraulic oil ISO VG 68 (210 L)", "Consumables", "drum", 24500.0, 6, 6, 4, 10, 7, "V-107"),
    ("CN-CLT-018", "Soluble cutting fluid (20 L)", "Consumables", "can", 3400.0, 12, 9, 10, 30, 7, "V-107"),
    ("CN-GRS-019", "Lithium grease EP2 (18 kg)", "Consumables", "bucket", 4100.0, 3, 3, 5, 12, 7, "V-107"),
    ("RM-PLY-020", "ABS granules natural", "Raw material", "kg", 198.0, 1500, 1500, 800, 2000, 9, "V-103"),
]

# po, line, vendor, sku, qty, price, ordered_days_ago, promised_days_ago (negative = future)
PO_LINES = [
    ("PO-24101", "1", "V-101", "RM-STL-001", 5000, 68.5, 52, 40),
    ("PO-24101", "2", "V-101", "RM-STL-002", 3000, 92.0, 52, 40),
    ("PO-24102", "1", "V-102", "CP-BRG-006", 4000, 86.0, 45, 36),
    ("PO-24102", "2", "V-102", "CP-BRG-007", 1200, 215.0, 45, 36),
    ("PO-24103", "1", "V-104", "PK-BOX-014", 8000, 48.0, 40, 34),
    ("PO-24104", "1", "V-108", "RM-CST-004", 400, 1180.0, 38, 14),
    ("PO-24104", "2", "V-108", "RM-ALU-003", 1500, 245.0, 38, 22),
    ("PO-24105", "1", "V-106", "EL-MTR-011", 60, 7450.0, 35, 15),
    ("PO-24105", "2", "V-106", "EL-SWT-013", 150, 640.0, 35, 20),
    ("PO-24106", "1", "V-105", "CP-FST-008", 200, 540.0, 30, 24),
    ("PO-24106", "2", "V-105", "CP-FST-009", 120, 380.0, 30, 24),
    ("PO-24107", "1", "V-103", "RM-PLY-005", 1000, 310.0, 26, 16),
    ("PO-24108", "1", "V-107", "CN-OIL-017", 10, 24500.0, 22, 15),
    ("PO-24108", "2", "V-107", "CN-CLT-018", 30, 3400.0, 22, 15),
    ("PO-24109", "1", "V-102", "CP-SEL-010", 5000, 42.0, 18, 10),
    ("PO-24110", "1", "V-104", "PK-PLT-016", 250, 780.0, 15, 8),
    ("PO-24111", "1", "V-101", "RM-STL-002", 2500, 92.0, 9, -5),
    ("PO-24112", "1", "V-106", "EL-CBL-012", 40, 3150.0, 7, -1),
    ("PO-24113", "1", "V-103", "RM-PLY-020", 2000, 198.0, 5, -4),
    ("PO-24114", "1", "V-108", "RM-CST-004", 200, 1180.0, 3, -18),
]

# receipt, po, line, qty, received_days_ago
RECEIPTS = [
    ("GRN-5501", "PO-24101", "1", 5000, 41), ("GRN-5502", "PO-24101", "2", 3000, 43),
    ("GRN-5503", "PO-24102", "1", 4000, 35), ("GRN-5504", "PO-24102", "2", 700, 30),
    ("GRN-5505", "PO-24103", "1", 8000, 34), ("GRN-5506", "PO-24104", "2", 1500, 25),
    ("GRN-5507", "PO-24105", "1", 40, 12), ("GRN-5508", "PO-24106", "1", 200, 24),
    ("GRN-5509", "PO-24106", "2", 130, 23), ("GRN-5510", "PO-24107", "1", 1000, 17),
    ("GRN-5511", "PO-24108", "1", 10, 15), ("GRN-5512", "PO-24108", "2", 30, 14),
    ("GRN-5513", "PO-24109", "1", 5000, 9), ("GRN-5514", "PO-24110", "1", 250, 8),
]

# invoice, vendor, po, line, qty, price, days_ago
INVOICES = [
    ("DST/2611", "V-101", "PO-24101", "1", 5000, 68.5, 38),
    ("DST/2611", "V-101", "PO-24101", "2", 3000, 92.0, 38),
    ("CBC-7781", "V-102", "PO-24102", "1", 4000, 86.0, 33),
    ("CBC-7781", "V-102", "PO-24102", "2", 1200, 215.0, 33),
    ("SLP-0912", "V-104", "PO-24103", "1", 8000, 48.0, 31),
    ("NC-3320", "V-108", "PO-24104", "2", 1500, 262.0, 22),
    ("BES-4471", "V-106", "PO-24105", "1", 40, 7450.0, 10),
    ("PF-1188", "V-105", "PO-24106", "1", 200, 540.0, 21),
    ("PF-1188", "V-105", "PO-24106", "2", 130, 380.0, 21),
    ("WP-5520", "V-103", "PO-24107", "1", 1000, 310.0, 14),
    ("KL-2290", "V-107", "PO-24108", "1", 10, 24500.0, 12),
    ("KL-2290", "V-107", "PO-24108", "2", 30, 3610.0, 12),
    ("CBC-7802", "V-102", "PO-24109", "1", 5000, 42.0, 7),
    ("SLP-0950", "V-104", "PO-24110", "1", 250, 780.0, 6),
    ("SLP-0950", "V-104", "PO-24110", "1", 250, 780.0, 6),
]


def sample_dataset(as_of=None):
    as_of = as_of or date.today()
    day = lambda n: (as_of - timedelta(days=n)).isoformat()
    return {
        "company": COMPANY, "currency": "INR", "as_of": as_of.isoformat(),
        "vendors": [dict(zip(("vendor_id", "name", "category", "payment_terms_days"), v)) for v in VENDORS],
        "items": [dict(zip(("sku", "description", "category", "unit", "unit_cost", "on_hand", "counted",
                            "reorder_point", "reorder_qty", "lead_time_days", "preferred_vendor"), i)) for i in ITEMS],
        "po_lines": [{"po_number": p, "line": l, "vendor_id": v, "sku": s, "qty_ordered": q, "unit_price": pr,
                      "order_date": day(o), "promised_date": day(d)} for p, l, v, s, q, pr, o, d in PO_LINES],
        "receipts": [{"receipt_id": r, "po_number": p, "line": l, "qty_received": q, "received_date": day(d)}
                     for r, p, l, q, d in RECEIPTS],
        "invoice_lines": [{"invoice_number": i, "vendor_id": v, "po_number": p, "line": l, "qty_invoiced": q,
                           "unit_price": pr, "invoice_date": day(d)} for i, v, p, l, q, pr, d in INVOICES],
    }
