from email.message import EmailMessage
from email import policy, message_from_bytes
import unittest
import base64
from unittest.mock import Mock
from mailfiles import validate, metadata, smtp_files, mime_files, graph_files, outlook_files


class Files(unittest.TestCase):
    def setUp(self):
        self.files = validate([{"name":"报价.txt", "data":"SGVsbG8="}])

    def test_mail_round_trip(self):
        msg = EmailMessage()
        msg.set_content("ok")
        smtp_files(msg, self.files)
        result = message_from_bytes(msg.as_bytes(),policy=policy.default)
        items = mime_files(result)
        self.assertEqual(mime_files(result,items[0]["id"]),("报价.txt",b"Hello"))

    def test_graph_round_trip(self):
        data = graph_files(self.files)[0]
        query = Mock(side_effect=[{"value":[dict(data,id="x/y",size=5)]},data])
        self.assertEqual(outlook_files(query,"mock","m","x/y"),("报价.txt",b"Hello"))
        self.assertTrue(query.call_args.args[1].endswith("x%2Fy"))

    def test_rule_reference(self):
        details = metadata(self.files)
        self.assertNotIn("data",details[0])
        self.assertEqual(validate(details,self.files),self.files)
        with self.assertRaises(KeyError):
            validate(details,[])

    def test_size_and_invalid_content(self):
        for data in ["", "not-a-file",base64.b64encode(b"x"*2097153).decode()]:
            with self.assertRaises(ValueError):
                validate([dict(data=data,name="test.txt")])
