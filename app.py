"""Traitement des lots de notifications Messenger."""

from flask import current_app, request
from requests import RequestException

from config import me, token
from send import senderator, send_share, send_paquet
from toolkit import build_choix, construct_text, download_menu, extract_ponct


def text_messages(entries):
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
            if isinstance(mid, str) and mid:
                if mid in seen:
                    continue
                seen.add(mid)
            yield identity, extract_ponct(text).split()


def webhook_get():
    payload = request.get_json(silent=True)
    if not isinstance(payload, dict) or not isinstance(payload.get("entry"), list):
        return "Notification invalide", 400
    if not token:
        return "Envoi non configuré", 503
    choices = build_choix()
    menu = None
    failed = False
    for sender, words in text_messages(payload["entry"]):
        if "menu" in words and menu is None:
            try:
                menu = download_menu()
            except (OSError, ValueError):
                current_app.logger.warning("Menu indisponible")
                menu = ([], 0)
        items, split = menu or ([], 0)
        response = construct_text(items, words, split)
        try:
            if response == "partager":
                send_paquet(token, send_share(sender))
            else:
                senderator(token, sender, response, choices)
        except RequestException:
            failed = True
            current_app.logger.warning("Échec d’envoi Messenger")
    if failed:
        return "Envoi indisponible", 502
    return "OK"
