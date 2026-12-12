"""Entrée Flask du bot Messenger."""

import hmac
import os

from flask import Flask, Response, render_template, request

from app import webhook_get
from config import FB_VERIFY_TOKEN

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 1024 * 1024


@app.post("/")
def start_post():
    secret = os.environ.get("FB_APP_SECRET")
    if not secret:
        return "Webhook non configuré", 503
    expected = "sha256=" + hmac.digest(secret.encode(), request.get_data(), "sha256").hex()
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not hmac.compare_digest(signature.encode(), expected.encode()):
        return "Signature incorrecte", 403
    return webhook_get()


@app.get("/")
def start_get():
    supplied = request.args.get("hub.verify_token", "")
    if not FB_VERIFY_TOKEN or not hmac.compare_digest(supplied.encode(), FB_VERIFY_TOKEN.encode()):
        return "Jeton incorrect", 403
    challenge = request.args.get("hub.challenge")
    if request.args.get("hub.mode") != "subscribe" or not challenge:
        return "Requête de vérification incomplète", 400
    return Response(challenge, mimetype="text/plain")


@app.get("/confidentialite")
def confident():
    return render_template("index.html")


if __name__ == "__main__":
    app.run()
