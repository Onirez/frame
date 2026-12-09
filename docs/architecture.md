# Architecture

```
navigateur (web/)  ⇄  server/frame_server.py  →  gallery-dl  →  x.com
                          │
                          ├─ library/   médias, ZIP, .trash
                          └─ config/    x_cookies.json, hash_cache.json
```

## Serveur (`server/frame_server.py`)
Python standard (`ThreadingHTTPServer`), un seul fichier, une seule dépendance : gallery-dl.

| Route | Rôle |
|---|---|
| `GET /api/files` | médias + groupes de doublons exacts |
| `GET /api/session` | `{connected}` |
| `POST /api/connect`, `/api/disconnect` | enregistre / supprime la session X |
| `POST /api/login`, `/api/lock` | mot de passe du mode téléphone : déverrouille / verrouille l'appareil (cookie `frame_auth`) |
| `POST /api/download` | ajoute un lien à la file (401 si non connecté) |
| `GET /api/queue`, `POST /api/queue-remove`, `/api/queue-clear` | file d'attente |
| `POST /api/delete`, `/api/delete-archive` | déplace vers `.trash` |
| autres chemins | interface (`web/`) ou médias (`library/`), avec requêtes *Range* pour les vidéos |

- **File d'attente** : liste FIFO + condition variable, un seul téléchargement à la fois, 10 s de pause entre deux comptes.
- **Limites de débit** : un handler de log sur le logger `twitter` de gallery-dl repère « Waiting for… » et met le message à jour.
- **Doublons exacts** : taille → empreinte d'un échantillon (début/milieu/fin) → SHA-256, mises en cache dans `hash_cache.json`.
- **Mot de passe** (mode téléphone) : `gate()` filtre toute requête ; seuls `login.html`, `login.js`, `styles.css`, `icon.svg`, `manifest` et `/api/login` passent sans jeton. Ce PC (localhost et ses propres adresses) est exempté. Blocage progressif des essais par adresse, jetons aléatoires en mémoire (30 jours).
- Les erreurs de connexion coupée par le navigateur (lecture vidéo interrompue) sont ignorées.

## Interface (`web/`)
HTML + CSS + JavaScript sans framework ni build.
- **Similaires** : empreinte perceptuelle dHash 256 bits calculée par `canvas` (vidéos : image extraite), mise en cache dans `localStorage`, regroupement par union-find.
- **Performance** : vidéos chargées via `IntersectionObserver`, préchargement des miniatures suivantes en tâche de fond, lecteurs vidéo libérés quand la visionneuse s'ouvre.
- **Mobile** : visionneuse plein écran, gestes tactiles, barre de sélection fixe.
