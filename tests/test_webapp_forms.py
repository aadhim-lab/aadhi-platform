"""Forms of applications without an API are sent the way a browser sends them, and a refusal says why."""
import os
import threading
import unittest
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from services.core import agent_actions, webapp_connector


class ShopApp(BaseHTTPRequestHandler):
    """A PHP-like library: it saves only when its button was pressed, and answers a refusal with the form."""
    books, answer, seen, script, action = [], "", {}, "", "/admin/add-book"

    def _send(self, code, body, headers=(), body_only=""):
        self.send_response(code)
        self.send_header("Content-Type", "text/html")
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body_only.encode() if body_only else f"<html><title>Library</title><body>{body}</body></html>".encode())

    def _form(self, extra=""):
        self._send(200, f'''<h1>Add Book</h1><script>function save(){{ toastr.success("Book saved") }}</script>{extra}<script>{ShopApp.script}</script>
          <form id="bookForm" action="{ShopApp.action}" method="post" enctype="multipart/form-data"><input type="hidden" name="_token" value="abc">
          <label>Book name <span>*</span></label><input name="name">
          <label for="p">Publisher *</label><input id="p" name="publisher">
          <label for="d">Publish date</label><input type="date" id="d" name="published">
          <label for="c">Category</label><select id="c" name="category" required><option value="">Choose</option><option value="4">Law</option></select>
          <label><input type="radio" name="stock" value="1"> Available</label><label><input type="radio" name="stock" value="0"> Out of stock</label>
          <input name="old" value="x" disabled><label for="f">Cover</label><input type="file" id="f" name="cover">
          <button type="reset" name="clear">Reset</button><button type="submit" name="save_book" value="1">Save book</button></form>''')

    def do_GET(self):
        url = urlsplit(self.path)
        if url.path == "/":
            return self._send(200, '<a href="/admin/add-book">Add Book</a><a href="/admin/books">Books</a>')
        if url.path == "/admin/add-book":
            return self._form()
        if url.path == "/js/books.js":
            return self._send(200, "", body_only="$(document).on('submit', '#bookForm', function (e) { e.preventDefault(); $.ajax({url: '/admin/store-book', type: 'POST'}) })")
        page, size = int(parse_qs(url.query).get("page", ["1"])[0]), 2
        rows = ShopApp.books[(page - 1) * size:page * size]
        links = "".join(f'<a href="/admin/books?page={n}">{n}</a>' for n in range(1, (len(ShopApp.books) + size - 1) // size + 1))
        self._send(200, "<table><tr><th>Name</th><th>Publisher</th></tr>" + "".join(f"<tr><td>{b['name']}</td><td>{b['publisher']}</td></tr>" for b in rows) + "</table>" + links)

    def do_POST(self):
        raw = self.rfile.read(int(self.headers["Content-Length"]))
        message = BytesParser().parsebytes(b"Content-Type: " + self.headers["Content-Type"].encode() + b"\r\n\r\n" + raw)
        parts = message.get_payload() if message.is_multipart() else []
        sent = {p.get_param("name", header="content-disposition"): p.get_payload(decode=True).decode("utf-8", "replace") for p in parts}
        ShopApp.seen = {"path": self.path, "script": self.headers["X-Requested-With"], "pictures": [p.get_payload(decode=True)[:4] for p in parts if p.get_filename()], "fields": sent, "referer": self.headers["Referer"], "files": [p.get_param("name", header="content-disposition") for p in parts if p.get_param("filename", header="content-disposition") is not None]}
        if ShopApp.answer.startswith("{"):
            self.send_response(422)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            return self.wfile.write(ShopApp.answer.encode())
        if ShopApp.answer or "save_book" not in sent:
            return self._form(ShopApp.answer)
        ShopApp.books.append(sent)
        self._send(302, "", [("Location", "/admin/books")])

    def log_message(self, *args):
        pass


class WebFormTests(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"AADHI_CONNECTOR_ALLOW_PRIVATE": "1"})
        env.start()
        self.addCleanup(env.stop)
        ShopApp.books, ShopApp.answer, ShopApp.script, ShopApp.action = [], "", "", "/admin/add-book"
        server = ThreadingHTTPServer(("127.0.0.1", 0), ShopApp)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.url = f"http://127.0.0.1:{server.server_port}"
        self.tools = {t["title"]: t for t in webapp_connector.discover(self.url, "", "")[0]}
        self.book = {"name": "Indian Law", "publisher": "Chand", "published": "15/01/2023", "category": "4", "stock": "1"}

    def save(self, **changes):
        return webapp_connector.call(self.url, "", "", self.tools["Add Book"], {**self.book, **changes})

    def test_the_form_is_understood(self):
        schema = self.tools["Add Book"]["input_schema"]
        self.assertEqual({n: p["title"] for n, p in schema["properties"].items()},
                         {"name": "Book name", "publisher": "Publisher", "published": "Publish date", "category": "Category", "stock": "Stock", "cover": "Cover"})
        self.assertEqual(schema["required"], ["name", "publisher", "category"])  # by the attribute or a star
        self.assertEqual((schema["properties"]["stock"]["enum"], schema["properties"]["stock"]["x-labels"]), (["1", "0"], ["Available", "Out of stock"]))
        self.assertEqual(schema["properties"]["published"]["format"], "date")

    def test_it_is_sent_like_a_browser_does(self):
        result, failed = self.save()
        self.assertEqual((failed, result["confirmed"]), (False, True), result)
        self.assertEqual(ShopApp.seen["fields"], {"_token": "abc", **self.book, "published": "2023-01-15", "save_book": "1", "cover": ""})
        self.assertEqual((ShopApp.seen["files"], ShopApp.seen["referer"]), (["cover"], self.url + "/admin/add-book"))

    def test_a_refusal_says_why(self):
        for answer, expected in (('<script>toastr.error("The ISBN is already used")</script>', "The ISBN is already used"),
                                 ("<script>Swal.fire({icon: 'error', title: 'Publisher is unknown', timer: 5})</script>", "Publisher is unknown"),
                                 ("<p>SQLSTATE[22007]: Invalid datetime format</p>", "SQLSTATE[22007]"),
                                 ('{"message": "Invalid", "errors": {"isbn": ["The ISBN has already been taken."]}}', "The ISBN has already been taken.")):
            ShopApp.answer = answer
            result, _ = self.save()
            self.assertIn(expected, result["message"])
            self.assertFalse(result["confirmed"])
        ShopApp.answer = "<b></b>"  # nothing said: the text of the page's own script is not taken for an answer
        result, failed = self.save(publisher="")
        self.assertEqual((failed, result["confirmed"]), (False, False))
        self.assertIn("they were empty: Publisher.", result["message"])
        result, _ = self.save()
        self.assertIn("These were empty, and one of them may be needed: Cover (a file).", result["message"])

    def test_a_reason_is_found_wherever_the_page_shows_it(self):
        for answer, expected in (("<section><b>Author</b><i>Please select an author for this book</i></section>", "Please select an author for this book"),
                                 ("<script>var notes = ['The cover image must be a picture'];</script>", "The cover image must be a picture"),
                                 ("<script>swal('Error!', 'Stock location is unknown', 'error')</script>", "Stock location is unknown")):
            ShopApp.answer = answer
            self.assertIn(f"answered: “{expected}”", self.save()[0]["message"])

    def test_a_form_that_a_script_sends(self):
        for script in ("$('#bookForm').on('submit', function (e) { e.preventDefault(); $.ajax({type: 'POST', url: '/admin/store-book', data: $(this).serialize()}) });",
                       "</script><script src='/js/books.js'>"):
            ShopApp.script = script
            self.assertTrue(self.save()[0]["confirmed"])
            self.assertEqual((ShopApp.seen["path"], ShopApp.seen["script"]), ("/admin/store-book", "XMLHttpRequest"))
        for script in ("$('#bookForm').validate();\n$('#c').change(function () { $.ajax({url: '/admin/add-sub', type: 'POST'}) });",  # another field's request
                       "$('#bookForm').submit(function () { $('.wait').show() });"):
            ShopApp.script = script
            self.save()
            self.assertEqual((ShopApp.seen["path"], ShopApp.seen["script"]), ("/admin/add-book", None))

    def test_an_address_relative_to_the_page(self):
        ShopApp.action = "add-book?step=1"
        tool = {t["title"]: t for t in webapp_connector.discover(self.url, "", "")[0]}["Add Book"]
        self.assertTrue(webapp_connector.call(self.url, "", "", tool, self.book)[0]["confirmed"])
        self.assertEqual(ShopApp.seen["path"], "/admin/add-book?step=1")

    def test_a_placeholder_picture_for_sample_records(self):
        self.assertTrue(self.save(cover="placeholder")[0]["confirmed"])
        self.assertEqual(ShopApp.seen["pictures"], [b"\x89PNG"])
        fields = self.tools["Add Book"]["input_schema"]["properties"]
        sample = agent_actions._clean([agent_actions._completed({"name": "A", "publisher": "B", "stock": "Out of stock"}, fields)], fields, ["name"])
        self.assertEqual(sample, [{"name": "A", "publisher": "B", "category": "4", "stock": "0", "cover": "placeholder"}])

    def test_what_a_browser_would_not_send_is_not_sent(self):
        for changes, expected in (({"category": ""}, "needs Category"), ({"published": "2023"}, "Publish date needs a full date")):
            ShopApp.seen = {}
            with self.assertRaisesRegex(webapp_connector.WebAppError, expected):
                self.save(**changes)
            self.assertEqual(ShopApp.seen, {})

    def test_the_form_can_be_read_again(self):
        old = {**self.tools["Add Book"], "title": "Add Book", "input_schema": {"type": "object", "properties": {"name": {"type": "string"}}}}
        self.assertEqual(webapp_connector.read_form(self.url, "", "", old), self.tools["Add Book"])

    def test_a_list_in_pages_is_read_to_its_end(self):
        ShopApp.books = [{"name": f"Book {n}", "publisher": "P"} for n in range(1, 8)]
        data, _ = webapp_connector.call(self.url, "", "", self.tools["Books"], {})
        self.assertEqual([r["Name"] for r in data["records"]], [f"Book {n}" for n in range(1, 8)])
        ShopApp.books = [{"name": f"Book {n}", "publisher": "P"} for n in range(1, 61)]
        data, _ = webapp_connector.call(self.url, "", "", self.tools["Books"], {})
        self.assertIn("Book 60", [r["Name"] for r in data["records"]])
        self.assertLessEqual(len(data["records"]), 2 * webapp_connector.MAX_LIST_PAGES)


if __name__ == "__main__":
    unittest.main()
