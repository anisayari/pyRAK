import hmac
import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from unittest.mock import patch

import requests

import index
from app import DeliveryCache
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
        self.enterContext(patch("app.deliveries", DeliveryCache()))
        self.enterContext(patch.dict(os.environ, {"FB_APP_SECRET": "offline-test"}))
        self.enterContext(patch("app.token", "outbound-test"))
        self.sender = self.enterContext(patch("app.senderator"))
        self.download = self.enterContext(patch("app.download_menu", return_value=([], 0)))

    def post(self, payload):
        data = json.dumps(payload).encode()
        digest = hmac.digest(b"offline-test", data, "sha256").hex()
        return index.app.test_client().post(
            "/", data=data, content_type="application/json",
            headers={"X-Hub-Signature-256": f"sha256={digest}"},
        )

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

    def test_partial_retry_sends_only_the_failed_message(self):
        events = [{"sender": {"id": sender}, "message": {"text": "Horaires", "mid": "m1"}}
                  for sender in ("one", "two", "three")]
        payload = {"entry": [{"messaging": events}]}
        self.sender.side_effect = [None, requests.Timeout("test"), None, None]
        with self.assertLogs(index.app.logger, level="WARNING"):
            self.assertEqual(self.post(payload).status_code, 502)
        self.assertEqual(self.post(payload).status_code, 200)
        self.assertEqual(self.post(payload).status_code, 200)
        self.assertEqual([call.args[1] for call in self.sender.call_args_list], ["one", "two", "three", "two"])

    def test_overlapping_requests_do_not_acknowledge_an_unfinished_send(self):
        started, release = Event(), Event()

        def wait_then_fail(*args):
            started.set()
            self.assertTrue(release.wait(5))
            raise requests.Timeout("test")

        self.sender.side_effect = wait_then_fail
        event = {"sender": {"id": "test1"}, "message": {"text": "Horaires", "mid": "m1"}}
        payload = {"entry": [{"messaging": [event]}]}
        with self.assertLogs(index.app.logger, level="WARNING"), ThreadPoolExecutor(1) as pool:
            first = pool.submit(self.post, payload)
            try:
                self.assertTrue(started.wait(5))
                self.assertEqual(self.post(payload).status_code, 503)
                self.sender.assert_called_once()
            finally:
                release.set()
            self.assertEqual(first.result(timeout=5).status_code, 502)
        self.sender.side_effect = None
        self.assertEqual(self.post(payload).status_code, 200)
        self.assertEqual(self.post(payload).status_code, 200)
        self.assertEqual(self.sender.call_count, 2)

    @patch("app.send_paquet")
    def test_share_and_missing_menu_choice_need_no_download_on_replay(self, share):
        events = [{"sender": {"id": "test"}, "message": {"text": text, "mid": str(i)}}
                  for i, text in enumerate(["Partager", "Menu ?"])]
        for _ in range(2):
            self.assertEqual(self.post({"entry": [{"messaging": events}]}).status_code, 200)
        self.download.assert_not_called()
        share.assert_called_once()
        self.sender.assert_called_once()
        self.assertIn("Quel menu", self.sender.call_args.args[2])

    def test_cache_size_and_expiry_allow_legitimate_later_deliveries(self):
        cache = DeliveryCache(limit=2, lifetime=30)
        with patch("app.time.monotonic", return_value=2) as clock:
            for key in (b"one", b"two", b"three"):
                self.assertEqual(cache.begin(key), "new")
                cache.finish(key, True)
            self.assertEqual(cache.begin(b"two"), "sent")
            self.assertEqual(cache.begin(b"one"), "new")
            cache.finish(b"one", False)
            clock.return_value = 32
            self.assertEqual(cache.begin(b"two"), "new")

    @patch("toolkit.urllib.request.urlopen")
    def test_oversized_download_is_bounded(self, get):
        from toolkit import download_menu

        stream = get.return_value.__enter__.return_value
        stream.read.side_effect = lambda limit: b"x" * limit
        with self.assertRaises(ValueError):
            download_menu()
        stream.read.assert_called_once_with(2 * 1024 * 1024 + 1)

    def test_text_messages_preserves_the_original_pair_interface(self):
        from app import text_messages

        event = {"sender": {"id": "test1"}, "message": {"text": "Menu, Déjeuner !", "mid": "m1"}}
        self.assertEqual(list(text_messages([{"messaging": [event, event]}])), [("test1", ["menu", "dejeuner"])])
