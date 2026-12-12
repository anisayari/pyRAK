"""Lecture du menu et reconnaissance des commandes en français."""

import os
import re
import unicodedata
import urllib.request

from bs4 import BeautifulSoup


def parse_menu(page):
    soup = BeautifulSoup(page, "html.parser")
    result = []
    for row in soup.find_all("tr"):
        dish = row.select_one("td.col-md-4")
        label = row.select_one('td[align="left"]')
        if dish and label and dish is not label:
            result.append([dish.get_text(" ", strip=True), label.get_text(" ", strip=True)])
    starts = [i for i, (_, label) in enumerate(result) if label.casefold() == "plat 1"]
    # Le tableau historique termine par six plats de la cafétéria.
    if len(starts) < 2 or starts[1] >= len(result) - 6:
        raise ValueError("Structure du menu inconnue")
    return result, starts[1]


def download_menu():
    url = os.environ.get("RAK_MENU_URL", "https://services.telecom-bretagne.eu/rak/")
    with urllib.request.urlopen(url, timeout=5) as response:
        limit = 2 * 1024 * 1024
        page = response.read(limit + 1)
        if len(page) > limit:
            raise ValueError("Menu trop volumineux")
        return parse_menu(page)


def extract_ponct(texte):
    folded = unicodedata.normalize("NFD", texte.casefold())
    plain = "".join(c for c in folded if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", plain).strip()


def build_choix():
    return dict(enumerate(["Menu midi", "Menu soir", "Menu cafet", "Horaires", "Partager"]))


def menu_kind(words):
    words = set(words)
    if "menu" not in words:
        return None
    if words & {"midi", "dejeuner", "dejeune"}:
        return "midi"
    if "soir" in words:
        return "soir"
    if words & {"cafet", "cafete", "cafeteria", "cafeteriat", "cafetariat", "bar"}:
        return "cafet"
    return None


def construct_text(menu, mots_du_msg, index):
    words = set(mots_du_msg)
    if "menu" in words:
        kind = menu_kind(words)
        if kind == "midi":
            title, items = "du midi", menu[:index]
        elif kind == "soir":
            title, items = "du soir", menu[index:-6]
        elif kind == "cafet":
            title, items = "de la cafétéria", menu[-6:]
        else:
            return "Quel menu souhaites-tu consulter ? Choisis midi, soir ou cafétéria."
        if not items:
            return "Le menu est momentanément indisponible. Réessaie un peu plus tard."
        return f"Menu {title} :\n\n" + "\n\n".join(f"{label} : {dish}" for dish, label in items)
    if words & {"horaire", "horaires"}:
        return ("RAK :\nLundi au vendredi\n11h30 - 13h15\n19h15 - 20h00\n\n"
                "Samedi, dimanche et jours fériés\n12h15 - 13h\n19h15 - 20h00\n\n"
                "Vacances scolaires\n11h45 - 13h\n19h30 - 20h\n\n"
                "BAR :\nLundi au vendredi\n7h30 - 16h45")
    if "partager" in words:
        return "partager"
    return "Je peux t’indiquer les menus et les horaires du RAK."
