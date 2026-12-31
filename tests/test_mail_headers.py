"""The messages that leave Aadhi carry the headers spam filters expect."""
import os
import unittest
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from unittest.mock import MagicMock, patch

from services.core import mailer, smtp_mail


class MailHeaders(unittest.TestCase):
    def check(self, message):
        self.assertEqual(len(message.get_all("Date") or []), 1)
        self.assertLess(abs((datetime.now(timezone.utc) - parsedate_to_datetime(message["Date"])).total_seconds()), 60)
        self.assertTrue(message["Message-ID"].endswith("@aadhi.io>"))

    def test_platform_mail(self):
        env = {"AADHI_SMTP_HOST": "smtp.example.test", "AADHI_SMTP_PORT": "465", "AADHI_SMTP_USER": "admin@aadhi.io", "AADHI_MAIL_FROM": "admin@aadhi.io"}
        with patch.dict(os.environ, env), patch("services.core.mailer.smtplib.SMTP_SSL") as server:
            mailer._deliver("a@example.com", "Hello", "text", "<p>text</p>")
        message = server.return_value.__enter__.return_value.send_message.call_args.args[0]
        self.check(message)
        self.assertEqual(message["Auto-Submitted"], "auto-generated")

    def test_mail_through_the_organizations_own_mailbox(self):
        client = MagicMock()
        client.send_message.return_value = {}
        with patch("services.core.smtp_mail._open", return_value=client):
            smtp_mail.send("smtps://smtp.example.test:465", "admin@aadhi.io", "x", {"to": "a@example.com", "subject": "Hello", "body": "text"})
        self.check(client.send_message.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
