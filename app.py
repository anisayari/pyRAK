"""Traitement des lots de notifications Messenger."""

import hashlib
import json
import time
from collections import OrderedDict
from http.client import HTTPException
from threading import Lock

from flask import current_app, request
from requests import RequestException

from config import me, token
from send import send_paquet, send_share, senderator
from toolkit import build_choix, construct_text, download_menu, extract_ponct, menu_kind


class DeliveryCache:
    """Réserver les messages en cours et mémoriser les envois réussis dans ce processus."""

    def __init__(self, limit=4096, lifetime=600):
        self.limit = limit
        self.lifetime = lifetime
        self._sent = OrderedDict()
        self._pending = set()
        self._lock = Lock()

    def begin(self, key):
        if key is None:
            return "new"
        with self._lock:
            now = time.monotonic()
            while self._sent and next(iter(self._sent.values())) <= now:
                self._sent.popitem(last=False)
            if key in self._sent:
                return "sent"
            if key in self._pending:
                return "pending"
            self._pending.add(key)
            return "new"

    def finish(self, key, sent):
        if key is None:
            return
        with self._lock:
            self._pending.remove(key)
            if sent:
                self._sent[key] = time.monotonic() + self.lifetime
                if len(self._sent) > self.limit:
                    self._sent.popitem(last=False)


deliveries = DeliveryCache()


def text_messages(entries, *, include_key=False):
    seen = set()
    for entry in entries:
        messages = entry.get("messaging") if isinstance(entry, dict) else None
        if not isinstance(messages, list):
            continue
        for event in messages:
            if not isinstance(event, dict):
                continue
            sender, message = event.get("sender"), event.get("message")
            if not isinstance(sender, dict) or not isinstance(message, dict):
                continue
            identity = sender.get("id")
            if not isinstance(identity, str) or not identity or identity == me or message.get("is_echo"):
                continue
            text = message.get("text")
            if not isinstance(text, str) or not text.strip():
                continue
            mid = message.get("mid")
            key = None
            if isinstance(mid, str) and mid:
                # Aucune identité ni aucun texte en clair dans le cache.
                key = hashlib.sha256(json.dumps([identity, mid]).encode()).digest()
                if key in seen:
                    continue
                seen.add(key)
            words = extract_ponct(text).split()
            yield (identity, words, key) if include_key else (identity, words)


def webhook_get():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("entry"), list):
        return "Notification invalide", 400
    if not token:
        return "Envoi non configuré", 503
    choices = build_choix()
    menu = None
    failed = pending = False
    for sender, words, key in text_messages(payload["entry"], include_key=True):
        status = deliveries.begin(key)
        if status == "sent":
            continue
        if status == "pending":
            # L’autre requête peut encore échouer. Ne pas acquitter le lot trop tôt.
            pending = True
            continue
        sent = False
        try:
            if menu is None and menu_kind(words):
                try:
                    menu = download_menu()
                except (OSError, ValueError, HTTPException):
                    current_app.logger.warning("Menu indisponible")
                    menu = ([], 0)
            items, split = menu or ([], 0)
            response = construct_text(items, words, split)
            if response == "partager":
                send_paquet(token, send_share(sender))
            else:
                senderator(token, sender, response, choices)
            sent = True
        except (RequestException, ValueError):
            failed = True
            current_app.logger.warning("Échec d’envoi Messenger")
        finally:
            deliveries.finish(key, sent)
    if failed:
        return "Envoi indisponible", 502
    if pending:
        return "Envoi en cours", 503
    return "OK"
