# Architecture

```
navigateur (web/)  ⇄  server/frame_server.py  →  gallery-dl  →  x.com
                          │
                          ├─ library/   médias, ZIP, .trash
                          └─ config/    x_cookies.json, hash_cache.json, similar_cache.json, thumbs/
```

## Serveur (`server/frame_server.py`)
Python standard (`ThreadingHTTPServer`), un seul fichier. Dépendance requise : gallery-dl. Pillow et ffmpeg sont optionnels (miniatures et analyse des similaires côté serveur).

| Route | Rôle |
|---|---|
| `GET /api/files` | médias + groupes de doublons exacts + empreintes de similarité déjà calculées par le serveur (champ `sim`) + moteurs disponibles (miniatures, similaires) |
| `GET /api/thumb?u=…` | miniature JPEG d'un média (404 si impossible : l'interface retombe sur l'original) |
| `GET /api/session` | `{connected}` |
| `POST /api/connect`, `/api/disconnect` | enregistre / supprime la session X |
| `POST /api/login`, `/api/lock` | mot de passe du mode téléphone : déverrouille / verrouille l'appareil (cookie `frame_auth`) |
| `POST /api/download` | ajoute un lien à la file (401 si non connecté) |
| `GET /api/queue`, `POST /api/queue-remove`, `/api/queue-clear`, `/api/queue-control` | file d’attente ; pause, reprise et arrêt du téléchargement en cours |
| `GET /api/status?id=…` | état d'un téléchargement (message, médias, octets, durée) |
| `POST /api/delete`, `/api/delete-archive` | déplace vers `.trash` (409 si un fichier est utilisé ailleurs ; la réponse indique `busy` pour les fichiers restés en place) |
| autres chemins | interface (`web/`) ou médias (`library/`), avec requêtes *Range* pour les vidéos |

- **File d'attente** : liste FIFO + condition variable, un seul téléchargement à la fois, 10 s de pause entre deux comptes. Pause et arrêt passent par `DownloadControl`, consulté avant chaque média, pendant chaque transfert et pendant les attentes ; un arrêt garde les fichiers déjà reçus.
- **Limites de débit** : un handler de log sur le logger `twitter` de gallery-dl repère « Waiting for… » et met le message à jour.
- **Nom des médias** : gallery-dl écrit `{tweet_id}_{num}_@{auteur}_{date:%Y-%m-%d}.{ext}` ; les anciens `<id>_<n°>.<ext>` d'un compte sont renommés avant le téléchargement (`adopt_legacy_names`) pour ne pas être retéléchargés. L'interface lit l'identifiant en tête de nom pour trier.
- **Miniatures** : `make_thumbnail` produit un JPEG (480×600 max, orientation EXIF appliquée) par média, dans `thumbs/`, clé = chemin + taille + date. Au plus 2 en parallèle ; un échec est retenu 10 min pour ne pas refaire le travail à chaque affichage ; la miniature part avec le média à la corbeille et les anciennes (30 jours) sont purgées au démarrage.
- **Suppression** : l'attente d'un fichier verrouillé (Windows) est bornée à 5 s pour toute la demande, partagée entre les fichiers.
- **Doublons exacts** : taille → empreinte d'un échantillon (début/milieu/fin) → SHA-256, mises en cache dans `hash_cache.json`.
- **Mot de passe** (mode téléphone) : `gate()` filtre toute requête ; seuls `login.html`, `login.js`, `styles.css`, `icon.svg`, `manifest` et `/api/login` passent sans jeton. Ce PC (localhost et ses propres adresses) est exempté. Blocage progressif des essais par adresse, jetons aléatoires en mémoire (30 jours).
- Les erreurs de connexion coupée par le navigateur (lecture vidéo interrompue) sont ignorées.

## Interface (`web/`)
HTML + CSS + JavaScript sans framework ni build.
- **Similaires** : empreinte perceptuelle dHash 256 bits. Quand Pillow est présent (et ffmpeg pour les vidéos), c'est le **serveur** qui la calcule en arrière-plan (`sim_worker`, cache `similar_cache.json`) et la fournit avec `/api/files` ; sinon le navigateur la calcule par `canvas` (vidéos : image extraite) et la garde dans `localStorage`. Le regroupement se fait dans le navigateur, par union-find.
- **Performance** : la grille affiche les miniatures du serveur (`/api/thumb`) et n'est reconstruite que si la liste change (jamais derrière la visionneuse) ; sans miniature, vidéos chargées via `IntersectionObserver` ; préchargement des miniatures suivantes en tâche de fond.
- **Sélection** : en mode « Sélectionner », appui + glissement (souris/stylet) sélectionne la plage de miniatures entre la première et celle sous le curseur, avec défilement automatique aux bords.
- **Mobile** : visionneuse plein écran, gestes tactiles, barre de sélection fixe.
