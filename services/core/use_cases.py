"""Ready-made use cases, by type of business. Picking one fills in Agent Builder; the person can change every word.

Those with "app" work in any connected application: a web app with no API, an API connection or an MCP
server. The others are Aadhi's own agents and need no application.
"""

BUSINESSES = [("any", "Any business"), ("library", "Library"), ("shop", "Shop and retail"), ("trading", "Trading and distribution"),
              ("factory", "Manufacturing"), ("clinic", "Clinic and hospital"), ("school", "School and training"), ("hotel", "Hotel and restaurant"),
              ("property", "Property and rentals"), ("service", "Repairs and services"), ("office", "Office, HR and IT")]


def _app(id, businesses, title, what, jobs, *, every="every day at 9 am", adds=False):
    return {"id": id, "businesses": businesses, "title": title, "what": what, "app": True, "adds": adds, "name": title[:80],
            "text": f"Application: {{app}}. Each run: {jobs}. Runs: {every}."}


def _own(id, businesses, title, what, text):
    return {"id": id, "businesses": businesses, "title": title, "what": what, "app": False, "adds": False, "name": title[:80], "text": text}


USE_CASES = [
    _app("library-daily", ["library"], "Library: overdue books and daily check", "Lists overdue books, prepares a reminder for each member and shows what is still out.",
         "List overdue books and remind the members, Check active issues"),
    _app("library-add", ["library"], "Add new books from a list", "Reads your Google Sheet or Excel file on Drive and adds the new books.",
         "Add book, List books", adds=True),
    _app("shop-morning", ["shop"], "Shop: morning check", "Yesterday's orders, open returns and the product list, before you open.",
         "List orders, Check pending returns, List products"),
    _app("shop-products", ["shop", "trading"], "Add new products from a list", "Reads your supplier's price list and adds the products you do not have yet.",
         "Add product, List products", adds=True),
    _app("trading-orders", ["trading", "factory"], "Open purchase orders and deliveries", "Shows open purchase orders and deliveries that are late.",
         "Check open purchase orders, List overdue deliveries"),
    _app("trading-customers", ["trading", "service", "any"], "Add new customers from a list", "Turns a sheet of new contacts into customers in your application.",
         "Add customer, List customers", adds=True),
    _app("factory-orders", ["factory"], "Production orders that are late", "Lists late and running production orders every morning.",
         "List overdue production orders, Check active production orders", every="every weekday at 8 am"),
    _app("clinic-day", ["clinic"], "Clinic: today's appointments and reports", "Shows open appointments and lab reports that are still pending.",
         "List appointments, Check pending lab reports", every="every day at 8 am"),
    _app("clinic-patients", ["clinic"], "Register patients from a list", "Adds new patients from your sheet after you approve them.",
         "Add patient, List patients", adds=True),
    _app("school-fees", ["school"], "School: overdue fees and admissions", "Lists overdue fees, prepares a reminder for each parent and shows pending admissions.",
         "List overdue fees and remind the parents, Check pending admissions", every="every Monday at 9 am"),
    _app("school-students", ["school"], "Add students from a list", "Adds a class list to your school application.", "Add student, List students", adds=True),
    _app("hotel-day", ["hotel"], "Hotel: arrivals and open requests", "Shows bookings and guest requests that are still open.",
         "List bookings, Check open guest requests", every="every day at 7 am"),
    _app("property-rent", ["property"], "Rent that is overdue", "Lists tenants with overdue rent, prepares a reminder for each and shows open repairs.",
         "List overdue rent and remind the tenants, Check open repairs"),
    _app("service-jobs", ["service"], "Service jobs that need attention", "Shows open and overdue jobs so nothing is forgotten.",
         "Check open jobs, List overdue jobs", every="every weekday at 9 am"),
    _app("office-tickets", ["office"], "Tickets and tasks to finish", "Lists open tickets and overdue tasks for the team.",
         "Check open tickets, List overdue tasks", every="every weekday at 9 am"),
    _app("office-leave", ["office"], "Leave and staff overview", "Shows pending leave applications and the staff list.",
         "Check pending leave applications, List employees", every="every weekday at 9 am"),
    _app("any-daily", ["any"], "Daily check of any application", "Pick your application and change the jobs to the lists you use.",
         "List orders, Check open tasks, List overdue items"),
    _own("bills", ["any", "shop", "trading", "factory", "office", "property"], "Pay bills on time",
         "Finds bills that are due, holds duplicates and price jumps, and waits for your approval before anything is paid.",
         "Pay all our bills before they are due. Look 10 days ahead, hold anything over ₹3 lakh for me, and run every morning at 9 am."),
    _own("collect", ["trading", "factory", "service", "any"], "Collect overdue invoices",
         "Drafts a polite reminder for every overdue customer invoice.",
         "Every Monday, find customer invoices that are overdue, draft a polite reminder for each one, and let me approve before anything is sent."),
    _own("stock", ["shop", "factory", "trading"], "Never run out of stock", "Raises purchase requests before items run short.",
         "Watch our raw material stock every day and raise purchase requisitions when items will run short before the supplier can deliver."),
    _own("website", ["any", "shop", "hotel", "office"], "Know when a website goes down", "Checks your website and warns you.",
         "Check https://example.com every hour and alert me when it is down or slow."),
]


def catalogue():
    return {"businesses": [{"id": i, "name": n} for i, n in BUSINESSES], "use_cases": USE_CASES}
