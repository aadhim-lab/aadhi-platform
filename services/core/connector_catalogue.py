"""Default connector directory.

Templates are starting points: administrators add a connector from a template,
supply credentials, and AADHI verifies it with a live connection test before
its tools are offered to agents or AI clients.
"""

AUTH_TYPES = ("none", "bearer", "api_key", "basic")


def _p(description, required=False, kind="string", **extra):
    return {"type": kind, "description": description, "required": required, **extra}


def _odata_operations():
    return [
        {"name": "odata_query", "title": "Query entity set", "access": "read", "method": "GET",
         "path": "/{entity_set}", "query": {"$filter": "filter", "$select": "select", "$top": "top", "$orderby": "orderby"},
         "fixed_query": {"$format": "json"},
         "description": "Read records from an OData entity set with optional filter, select and top.",
         "params": {"entity_set": _p("Entity set name, for example A_PurchaseOrder", True, pattern=r"^[A-Za-z0-9_.()'=,-]{1,200}$"),
                    "filter": _p("OData $filter expression"), "select": _p("Comma-separated fields"),
                    "top": _p("Maximum records", kind="integer", minimum=1, maximum=1000), "orderby": _p("OData $orderby")}},
        {"name": "odata_create", "title": "Create record", "access": "write", "method": "POST",
         "path": "/{entity_set}", "body_arg": "record",
         "description": "Create a record through the system's OData service so its business rules apply.",
         "params": {"entity_set": _p("Entity set name", True, pattern=r"^[A-Za-z0-9_.]{1,200}$"),
                    "record": _p("Record fields", True, kind="object")}},
    ]


def _generic_operations():
    return [
        {"name": "http_get", "title": "GET request", "access": "read", "method": "GET", "path": "{path*}",
         "description": "Send a GET request to a path under the connector's base URL.",
         "params": {"path": _p("Path under the base URL, starting with /", True), "query": _p("Query parameters", kind="object")}},
        {"name": "http_write", "title": "Write request", "access": "write", "method": "{method}", "path": "{path*}", "body_arg": "body",
         "description": "Send a POST, PUT, PATCH or DELETE request to a path under the base URL.",
         "params": {"method": _p("HTTP method", True, enum=["POST", "PUT", "PATCH", "DELETE"]),
                    "path": _p("Path under the base URL, starting with /", True),
                    "query": _p("Query parameters", kind="object"), "body": _p("JSON request body", kind="object")}},
    ]


TEMPLATES = [
    # Built-in
    {"id": "sample_erp", "kind": "builtin", "category": "ERP", "name": "AADHI Sample ERP",
     "description": "A sandbox ERP with purchase orders, inventory, suppliers and invoices. Works without credentials, so agents and AI clients can be demonstrated safely.",
     "base_url": "builtin://sample-erp", "auth": ["none"], "featured": True},

    # Remote MCP servers
    {"id": "mcp_custom", "kind": "mcp", "category": "MCP", "name": "Custom MCP server",
     "description": "Connect any remote MCP server that supports the Streamable HTTP transport.",
     "base_url": "", "base_url_editable": True, "auth": list(AUTH_TYPES), "featured": True},
    {"id": "mcp_github", "kind": "mcp", "category": "Developer", "name": "GitHub",
     "description": "Repositories, issues, pull requests and code search through GitHub's remote MCP server.",
     "base_url": "https://api.githubcopilot.com/mcp/", "auth": ["bearer"],
     "auth_hint": "Use a fine-grained personal access token.", "docs_url": "https://github.com/github/github-mcp-server"},
    {"id": "mcp_microsoft_learn", "kind": "mcp", "category": "Knowledge", "name": "Microsoft Learn",
     "description": "Search official Microsoft documentation for Azure, Dynamics 365, Microsoft 365 and .NET.",
     "base_url": "https://learn.microsoft.com/api/mcp", "auth": ["none"],
     "docs_url": "https://learn.microsoft.com/training/support/mcp"},
    {"id": "mcp_aws_knowledge", "kind": "mcp", "category": "Knowledge", "name": "AWS Knowledge",
     "description": "Search AWS documentation, API references and architecture guidance.",
     "base_url": "https://knowledge-mcp.global.api.aws", "auth": ["none"],
     "docs_url": "https://awslabs.github.io/mcp/servers/aws-knowledge-mcp-server"},
    {"id": "mcp_cloudflare_docs", "kind": "mcp", "category": "Knowledge", "name": "Cloudflare Docs",
     "description": "Search Cloudflare developer documentation.",
     "base_url": "https://docs.mcp.cloudflare.com/mcp", "auth": ["none"],
     "docs_url": "https://github.com/cloudflare/mcp-server-cloudflare"},
    {"id": "mcp_deepwiki", "kind": "mcp", "category": "Developer", "name": "DeepWiki",
     "description": "Ask questions about public GitHub repositories and read their generated documentation.",
     "base_url": "https://mcp.deepwiki.com/mcp", "auth": ["none"], "docs_url": "https://docs.devin.ai/work-with-devin/deepwiki-mcp"},
    {"id": "mcp_context7", "kind": "mcp", "category": "Developer", "name": "Context7",
     "description": "Up-to-date library and framework documentation for code generation.",
     "base_url": "https://mcp.context7.com/mcp", "auth": ["none", "api_key"], "auth_header": "CONTEXT7_API_KEY",
     "docs_url": "https://github.com/upstash/context7"},
    {"id": "mcp_huggingface", "kind": "mcp", "category": "AI", "name": "Hugging Face",
     "description": "Search models, datasets, papers and Spaces on the Hugging Face Hub.",
     "base_url": "https://huggingface.co/mcp", "auth": ["none", "bearer"], "auth_hint": "Optional Hugging Face access token.",
     "docs_url": "https://huggingface.co/settings/mcp"},
    {"id": "mcp_stripe", "kind": "mcp", "category": "Payments", "name": "Stripe",
     "description": "Customers, invoices, payments and the Stripe knowledge base.",
     "base_url": "https://mcp.stripe.com", "auth": ["bearer"], "auth_hint": "Use a restricted API key.",
     "docs_url": "https://docs.stripe.com/mcp"},
    {"id": "mcp_linear", "kind": "mcp", "category": "Project management", "name": "Linear",
     "description": "Issues, projects and cycles in Linear.",
     "base_url": "https://mcp.linear.app/mcp", "auth": ["bearer"], "auth_hint": "Use a Linear API key or OAuth access token.",
     "docs_url": "https://linear.app/docs/mcp"},
    {"id": "mcp_notion", "kind": "mcp", "category": "Knowledge", "name": "Notion",
     "description": "Search and update pages and databases in a Notion workspace.",
     "base_url": "https://mcp.notion.com/mcp", "auth": ["bearer"], "auth_hint": "Requires a Notion OAuth access token.",
     "docs_url": "https://developers.notion.com/docs/mcp"},
    {"id": "mcp_sentry", "kind": "mcp", "category": "Developer", "name": "Sentry",
     "description": "Issues, errors and releases from Sentry.",
     "base_url": "https://mcp.sentry.dev/mcp", "auth": ["bearer"], "auth_hint": "Requires a Sentry OAuth access token.",
     "docs_url": "https://docs.sentry.io/product/sentry-mcp/"},

    # Enterprise REST and OData
    {"id": "rest_sap_odata", "kind": "rest", "category": "ERP", "name": "SAP S/4HANA (OData)",
     "description": "Read and create business documents through SAP OData services, preserving SAP validation and audit.",
     "base_url": "https://your-host/sap/opu/odata/sap/API_PURCHASEORDER_PROCESS_SRV", "base_url_editable": True,
     "auth": ["basic", "bearer"], "operations": _odata_operations()},
    {"id": "rest_dynamics365", "kind": "rest", "category": "ERP", "name": "Microsoft Dynamics 365",
     "description": "Dataverse Web API for Dynamics 365 Sales, Customer Service and Finance entities.",
     "base_url": "https://your-org.crm.dynamics.com/api/data/v9.2", "base_url_editable": True,
     "auth": ["bearer"], "auth_hint": "Microsoft Entra access token for the Dataverse resource.", "operations": _odata_operations()},
    {"id": "rest_oracle_fusion", "kind": "rest", "category": "ERP", "name": "Oracle Fusion Cloud ERP",
     "description": "Oracle Fusion REST resources for procurement, financials and supply chain.",
     "base_url": "https://your-host/fscmRestApi/resources/11.13.18.05", "base_url_editable": True, "auth": ["basic", "bearer"],
     "operations": [
         {"name": "list_resource", "title": "List resource items", "access": "read", "method": "GET", "path": "/{resource}",
          "query": {"q": "q", "limit": "limit", "fields": "fields"},
          "description": "List items of a Fusion REST resource such as purchaseOrders or suppliers.",
          "params": {"resource": _p("Resource name, for example purchaseOrders", True, pattern=r"^[A-Za-z0-9_]{1,100}$"),
                     "q": _p("Query filter, for example Status='OPEN'"), "limit": _p("Maximum items", kind="integer", minimum=1, maximum=500),
                     "fields": _p("Comma-separated fields")}},
     ]},
    {"id": "rest_salesforce", "kind": "rest", "category": "CRM", "name": "Salesforce",
     "description": "SOQL queries and record operations through the Salesforce REST API.",
     "base_url": "https://your-instance.my.salesforce.com/services/data/v61.0", "base_url_editable": True, "auth": ["bearer"],
     "operations": [
         {"name": "soql_query", "title": "Run SOQL query", "access": "read", "method": "GET", "path": "/query", "query": {"q": "soql"},
          "description": "Run a SOQL query, for example SELECT Id, Name FROM Account LIMIT 10.",
          "params": {"soql": _p("SOQL query", True)}},
         {"name": "get_record", "title": "Get record", "access": "read", "method": "GET", "path": "/sobjects/{object}/{id}",
          "description": "Read one record by object type and ID.",
          "params": {"object": _p("Object API name", True, pattern=r"^[A-Za-z0-9_]{1,80}$"), "id": _p("Record ID", True, pattern=r"^[A-Za-z0-9]{15,18}$")}},
         {"name": "create_record", "title": "Create record", "access": "write", "method": "POST", "path": "/sobjects/{object}", "body_arg": "fields",
          "description": "Create a record of the given object type.",
          "params": {"object": _p("Object API name", True, pattern=r"^[A-Za-z0-9_]{1,80}$"), "fields": _p("Field values", True, kind="object")}},
     ]},
    {"id": "rest_servicenow", "kind": "rest", "category": "ITSM", "name": "ServiceNow",
     "description": "Incidents, requests and any table through the ServiceNow Table API.",
     "base_url": "https://your-instance.service-now.com/api/now", "base_url_editable": True, "auth": ["basic", "bearer"],
     "operations": [
         {"name": "list_records", "title": "List table records", "access": "read", "method": "GET", "path": "/table/{table}",
          "query": {"sysparm_query": "query", "sysparm_limit": "limit", "sysparm_fields": "fields"},
          "description": "Read records from a table such as incident or sc_request.",
          "params": {"table": _p("Table name", True, pattern=r"^[a-z0-9_]{1,80}$"), "query": _p("Encoded query"),
                     "limit": _p("Maximum records", kind="integer", minimum=1, maximum=1000), "fields": _p("Comma-separated fields")}},
         {"name": "create_record", "title": "Create table record", "access": "write", "method": "POST", "path": "/table/{table}", "body_arg": "fields",
          "description": "Create a record, for example an incident.",
          "params": {"table": _p("Table name", True, pattern=r"^[a-z0-9_]{1,80}$"), "fields": _p("Field values", True, kind="object")}},
     ]},
    {"id": "rest_microsoft_graph", "kind": "rest", "category": "Productivity", "name": "Microsoft 365 (Graph)",
     "description": "Users, SharePoint sites, OneDrive files and mail through Microsoft Graph.",
     "base_url": "https://graph.microsoft.com/v1.0", "auth": ["bearer"], "auth_hint": "Microsoft Entra access token for Microsoft Graph.",
     "operations": [
         {"name": "list_users", "title": "List users", "access": "read", "method": "GET", "path": "/users", "query": {"$top": "top", "$search": "search"},
          "description": "List directory users.", "params": {"top": _p("Maximum users", kind="integer", minimum=1, maximum=999), "search": _p("Search expression")}},
         {"name": "search_sites", "title": "Search SharePoint sites", "access": "read", "method": "GET", "path": "/sites", "query": {"search": "query"},
          "description": "Find SharePoint sites by keyword.", "params": {"query": _p("Search keyword", True)}},
         {"name": "list_drive_items", "title": "List OneDrive files", "access": "read", "method": "GET", "path": "/me/drive/root/children",
          "description": "List files in the signed-in user's OneDrive root.", "params": {}},
         {"name": "send_mail", "title": "Send mail", "access": "write", "method": "POST", "path": "/me/sendMail", "body_arg": "message",
          "description": "Send an email as the signed-in user. Body follows the Graph sendMail schema.",
          "params": {"message": _p("sendMail request body", True, kind="object")}},
     ]},
    {"id": "rest_hubspot", "kind": "rest", "category": "CRM", "name": "HubSpot",
     "description": "Contacts, companies and deals through the HubSpot CRM API.",
     "base_url": "https://api.hubapi.com", "auth": ["bearer"], "auth_hint": "Private app access token.",
     "operations": [
         {"name": "list_objects", "title": "List CRM objects", "access": "read", "method": "GET", "path": "/crm/v3/objects/{object}",
          "query": {"limit": "limit", "properties": "properties"},
          "description": "List contacts, companies or deals.",
          "params": {"object": _p("Object type", True, enum=["contacts", "companies", "deals", "tickets"]),
                     "limit": _p("Maximum records", kind="integer", minimum=1, maximum=100), "properties": _p("Comma-separated properties")}},
         {"name": "create_object", "title": "Create CRM object", "access": "write", "method": "POST", "path": "/crm/v3/objects/{object}", "body_arg": "record",
          "description": "Create a contact, company or deal. Body is {\"properties\": {...}}.",
          "params": {"object": _p("Object type", True, enum=["contacts", "companies", "deals", "tickets"]), "record": _p("Request body", True, kind="object")}},
     ]},
    {"id": "rest_jira", "kind": "rest", "category": "Project management", "name": "Jira Cloud",
     "description": "Search and create Jira issues.",
     "base_url": "https://your-site.atlassian.net/rest/api/3", "base_url_editable": True, "auth": ["basic", "bearer"],
     "auth_hint": "Basic auth uses email:API token.",
     "operations": [
         {"name": "search_issues", "title": "Search issues", "access": "read", "method": "GET", "path": "/search/jql",
          "query": {"jql": "jql", "maxResults": "limit", "fields": "fields"},
          "description": "Search issues with JQL.",
          "params": {"jql": _p("JQL query", True), "limit": _p("Maximum issues", kind="integer", minimum=1, maximum=100), "fields": _p("Comma-separated fields")}},
         {"name": "create_issue", "title": "Create issue", "access": "write", "method": "POST", "path": "/issue", "body_arg": "issue",
          "description": "Create an issue. Body follows the Jira create issue schema.", "params": {"issue": _p("Issue body", True, kind="object")}},
     ]},
    {"id": "rest_slack", "kind": "rest", "category": "Communication", "name": "Slack",
     "description": "List channels and post messages through the Slack Web API.",
     "base_url": "https://slack.com/api", "auth": ["bearer"], "auth_hint": "Bot token beginning with xoxb-.",
     "operations": [
         {"name": "list_channels", "title": "List channels", "access": "read", "method": "GET", "path": "/conversations.list",
          "query": {"limit": "limit"}, "description": "List public channels.",
          "params": {"limit": _p("Maximum channels", kind="integer", minimum=1, maximum=1000)}},
         {"name": "post_message", "title": "Post message", "access": "write", "method": "POST", "path": "/chat.postMessage", "body_arg": "message",
          "description": "Post a message. Body is {\"channel\": \"C123\", \"text\": \"...\"}.", "params": {"message": _p("Message body", True, kind="object")}},
     ]},
    {"id": "rest_webhook", "kind": "rest", "category": "Automation", "name": "Outgoing webhook",
     "description": "Send JSON events to an HTTPS webhook such as Zapier, Make, n8n or Power Automate.",
     "base_url": "", "base_url_editable": True, "auth": list(AUTH_TYPES),
     "operations": [
         {"name": "send_event", "title": "Send event", "access": "write", "method": "POST", "path": "", "body_arg": "event",
          "description": "POST a JSON event to the webhook URL.", "params": {"event": _p("Event payload", True, kind="object")}},
     ]},
    {"id": "webapp_forms", "kind": "rest", "category": "ERP / CRM", "name": "Your web application (no API needed)",
     "description": "Connect any ERP, CRM or portal you sign in to in a browser. AADHI signs in, finds its data-entry forms (add customer, new lead, create order...) and lets agents fill them, with your approval.",
     "base_url": "", "base_url_editable": True, "auth": ["basic", "none"], "featured": True, "operations": [],
     "auth_hint": "Enter the sign-in as username:password. Use a dedicated user with only the rights the agent needs."},
    {"id": "rest_custom", "kind": "rest", "category": "REST", "name": "Custom REST API",
     "description": "Any JSON REST API. Reads and writes are permissioned separately.",
     "base_url": "", "base_url_editable": True, "auth": list(AUTH_TYPES), "operations": _generic_operations()},
    {"id": "rest_odata", "kind": "rest", "category": "REST", "name": "Custom OData service",
     "description": "Any OData v2 or v4 service.",
     "base_url": "", "base_url_editable": True, "auth": list(AUTH_TYPES), "operations": _odata_operations()},
]

BY_ID = {template["id"]: template for template in TEMPLATES}


def public():
    """Directory entries as shown to customers."""
    return [{
        "id": t["id"], "kind": t["kind"], "category": t["category"], "name": t["name"], "description": t["description"],
        "base_url": t["base_url"], "base_url_editable": bool(t.get("base_url_editable")), "auth": t["auth"],
        "auth_header": t.get("auth_header"), "auth_hint": t.get("auth_hint"), "docs_url": t.get("docs_url"),
        "featured": bool(t.get("featured")),
        "operations": [{"name": o["name"], "title": o["title"], "access": o["access"]} for o in t.get("operations", [])],
    } for t in TEMPLATES]
