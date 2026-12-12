# pyRAK

Bot Messenger qui fournit les horaires et les menus du restaurant de
l’IMT Atlantique. Les commandes reconnues incluent « Menu midi », « Menu
soir », « Menu cafétéria », « Horaires » et « Partager ».

## Installation locale

```sh
python3.12 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements.txt
python -m unittest -v
```

Les tests utilisent le client Flask et des réponses simulées. Ils ne nécessitent
aucune clé ni base de données.

## Configuration Messenger

Définir les secrets dans l’environnement du processus et les garder hors du dépôt.

| Variable | Rôle |
| --- | --- |
| `FB_VERIFY_TOKEN` | Valeur de vérification choisie pour l’abonnement |
| `FB_APP_SECRET` | Secret de l’application utilisé pour valider la signature SHA-256 des notifications |
| `FB_ACCESS_TOKEN` | Jeton de la page pour répondre aux messages |
| `MY_ID` | Identifiant de la page à ignorer lors du traitement |
| `FB_GRAPH_VERSION` | Version de l’API Graph, par défaut `v23.0` |
| `RAK_MENU_URL` | URL du tableau HTML, par défaut `https://services.telecom-bretagne.eu/rak/` |

Lancer le serveur de développement avec `python index.py`. La route `GET /`
répond au défi de vérification Messenger. La route `POST /` exige
`X-Hub-Signature-256` calculé sur le corps brut. Les événements dupliqués par
identifiant de message sont filtrés au sein de chaque lot. Un renvoi intégral
du lot après une erreur réseau peut entraîner des réponses en double.

Les horaires et le format du menu proviennent du projet d’origine. Vérifier
l’URL du restaurant, le tableau et les horaires avant toute mise en service.
Le lecteur attend deux sections commençant par « Plat 1 », suivies des six
lignes de la cafétéria. En cas d’indisponibilité, le bot le signale et reste
capable de répondre aux demandes d’horaires.
