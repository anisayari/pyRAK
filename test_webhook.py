import hmac
import json
import os
import unittest
from unittest.mock import patch

import requests

import index
from send import send_paquet
from toolkit import construct_text, extract_ponct, parse_menu


class MenuTests(unittest.TestCase):
    def test_accents_and_punctuation(self):
        self.assertEqual(extract_ponct("Déjeuner, MENU ?"), "dejeuner menu")
        self.assertIn("Quel menu", construct_text([], ["menu"], 0))
        self.assertIn("indisponible", construct_text([], ["menu", "soir"], 0))

    def test_parse_rows_and_distinct_sections(self):
        rows = [("Plat 1", "midi"), ("Plat 1", "soir")] + [("Dessert", f"fruit{i}") for i in range(6)]
        page = "<table>" + "".join(
            f'<tr><td align="left">{label}</td><td class="col-md-4"> {dish} </td></tr>'
            for label, dish in rows
        ) + "</table>"
        menu, split = parse_menu(page)
        self.assertEqual(split, 1)
        self.assertIn("Plat 1 : midi", construct_text(menu, ["menu", "dejeuner"], split))
        dinner = construct_text(menu, ["menu", "soir"], split)
        self.assertIn("Plat 1 : soir", dinner)
        self.assertNotIn("fruit", dinner)
        self.assertIn("fruit5", construct_text(menu, ["menu", "cafeteria"], split))
        with self.assertRaises(ValueError):
            parse_menu("<table></table>")


class WebhookTests(unittest.TestCase):
    def setUp(self):
        self.client = index.app.test_client()
        self.enterContext(patch.dict(os.environ, {"FB_APP_SECRET": "offline-test"}))
        self.enterContext(patch("app.token", "outbound-test"))
        self.sender = self.enterContext(patch("app.senderator"))
        self.download = self.enterContext(patch("app.download_menu", return_value=([], 0)))

    def post(self, payload):
        data = json.dumps(payload).encode()
        digest = hmac.digest(b"offline-test", data, "sha256").hex()
        return self.client.post("/", data=data, content_type="application/json",
                                headers={"X-Hub-Signature-256": f"sha256={digest}"})

    def test_verification_fails_closed_and_returns_plain_text(self):
        with patch("index.FB_VERIFY_TOKEN", None):
            self.assertEqual(self.client.get("/").status_code, 403)
        args = {"hub.mode": "subscribe", "hub.challenge": "<test>", "hub.verify_token": "check"}
        with patch("index.FB_VERIFY_TOKEN", "check"):
            response = self.client.get("/", query_string=args)
            self.assertEqual(response.data, b"<test>")
            self.assertEqual(response.mimetype, "text/plain")
            self.assertEqual(self.client.get("/?hub.verify_token=check").status_code, 400)

    def test_signature_and_invalid_payload(self):
        self.assertEqual(self.client.post("/", json={}).status_code, 403)
        self.assertEqual(self.post({"entry": None}).status_code, 400)
        with patch.dict(os.environ, {"FB_APP_SECRET": ""}):
            self.assertEqual(self.post({"entry": []}).status_code, 503)
        self.sender.assert_not_called()

    def test_batches_duplicates_and_echoes(self):
        event = {"sender": {"id": "test1"}, "message": {"text": "Horaires ?", "mid": "m1"}}
        echo = {"sender": {"id": "test1"}, "message": {"text": "menu", "is_echo": True}}
        second = {"sender": {"id": "test2"}, "message": {"text": "bonjour"}}
        result = self.post({"entry": [{"messaging": [None, event, echo, event]},
                                      {"messaging": [second, {"delivery": {}}]}]})
        self.assertEqual(result.status_code, 200)
        self.assertEqual([call.args[1] for call in self.sender.call_args_list], ["test1", "test2"])
        self.download.assert_not_called()

    def test_menu_failure_is_cached_for_one_batch(self):
        self.download.side_effect = TimeoutError()
        event = {"sender": {"id": "test1"}, "message": {"text": "Menu midi!"}}
        self.assertEqual(self.post({"entry": [{"messaging": [event, event]}]}).status_code, 200)
        self.download.assert_called_once()
        self.assertIn("indisponible", self.sender.call_args.args[2])

    @patch("send.requests.post")
    def test_outgoing_requests_keep_token_out_of_url_and_fail_on_redirect(self, post):
        post.return_value.status_code = 302
        with self.assertRaises(requests.HTTPError):
            send_paquet("outbound-test", {})
        self.assertNotIn("outbound-test", post.call_args.args[0])
        self.assertIn("Authorization", post.call_args.kwargs["headers"])
        self.assertFalse(post.call_args.kwargs["allow_redirects"])
        self.assertIn("timeout", post.call_args.kwargs)
