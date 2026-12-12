# coding: utf-8

import os
import re

import requests

# POUR GENERER DES PAYLOAD :

def send_share(sender):
  texte = "Pyrak est un chatbot permettant de demander le menu du RAK, restaurant de l'IMT Atlantique"
  return {"recipient":{"id":sender },
  "message":{
    "attachment":{
      "type":"template",
      "payload":{
        "template_type":"button",
        "text":"Click pour permettre à tes potes de savoir ce qu'il y a au RAK!",
        "buttons":[
            {
            "type": "element_share",
            "share_contents": {
                "attachment": {
                    "type": "template",
                    "payload": {
                        "template_type": "generic",
                        "elements": [{
                            "title": "Pyrak Chatbot",
                            "subtitle": texte,
                            "default_action": {"type": "web_url","url": 'https://m.me/menupyrak/'},
                            "buttons": [{
                                  "type": "web_url",
                                  "url": 'https://m.me/menupyrak/',
                                  "title": 'Se lancer !'
                                }]
                            }]
                        }
                    }
                }
            }]
        }
    }}}
def send_text (sender,texte):

    return {'recipient': {'id': sender}, 'message': {'text': texte}}
def send_choix_multiple5(sender,texte,choix_dict):
  return {
  "recipient":{
    "id":sender
  },
  "message":{
    "text":texte,
    "quick_replies":[
      {
        "content_type":"text",
        "title":choix_dict[0],
        "payload":choix_dict[0],
      },
      {
        "content_type":"text",
        "title":choix_dict[1],
        "payload":choix_dict[1],
      },
      {
        "content_type":"text",
        "title":choix_dict[2],
        "payload":choix_dict[2],
      },
      {
        "content_type":"text",
        "title":choix_dict[3],
        "payload":choix_dict[3],
      },
      {
        "content_type":"text",
        "title":choix_dict[4],
        "payload":choix_dict[4],
      }
    ]
  }
 }

# ENVOYER UN PAYLOAD
def send_paquet(token, payload):
    version = os.environ.get("FB_GRAPH_VERSION", "v23.0")
    if not re.fullmatch(r"v[0-9]+[.][0-9]+", version):
        raise ValueError("Version Graph API incorrecte")
    response = requests.post(
        f"https://graph.facebook.com/{version}/me/messages",
        headers={"Authorization": f"Bearer {token}"},
        json=payload,
        timeout=(3, 10),
        allow_redirects=False,
    )
    if not 200 <= response.status_code < 300:
        raise requests.HTTPError("Messenger a refusé la réponse")


def senderator(token, sender, texte, choix_dict):
    send_paquet(token, send_choix_multiple5(sender, texte, choix_dict))
