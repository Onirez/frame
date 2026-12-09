# Frame

**Télécharge les photos et vidéos d'un post ou d'un compte X en meilleure qualité, puis garde-les dans une bibliothèque locale bien rangée.**
Frame tourne sur ton ordinateur : une page web, un petit serveur Python, et [gallery-dl](https://github.com/mikf/gallery-dl) pour le téléchargement. Rien n'est envoyé ailleurs que vers X.

![Accueil](docs/img/home.png)

## Fonctionnalités

**Télécharger**
- Un **post** (photos et vidéos séparées) ou un **compte entier** (tous les médias du profil, regroupés dans un seul ZIP, quelle que soit sa taille).
- **Meilleure qualité disponible** (`size: orig`, vidéos comprises).
- **File d'attente** : colle autant de liens que tu veux, ils sont traités un par un ; tu peux retirer un lien en attente.
- **Pause de 10 s entre deux comptes** pour espacer les requêtes vers X.
- **Limites de débit de X expliquées** : quand X ralentit les requêtes, la page affiche « Limite de X atteinte · reprise automatique dans… » au lieu de sembler bloquée.

**Ranger et nettoyer**
- Bibliothèque avec filtres (images / vidéos), **tris** (posts récents, derniers téléchargés, poids…), sélection multiple, suppression vers une **corbeille locale** (`.trash`, rien n'est perdu définitivement).
- **Doublons exacts** détectés côté serveur (taille → échantillon → SHA-256, avec cache), avec un bouton « Nettoyer les doublons » qui garde un exemplaire par groupe.
- **Images et vidéos similaires** (ré-encodées, recompressées, redimensionnées) détectées **dans ton navigateur** par empreinte perceptuelle, en tâche de fond ; « Nettoyer les similaires » garde la meilleure qualité.
- **Visionneuse** plein écran : zoom, navigation clavier et tactile (glisser pour changer de média ou fermer), suppression depuis l'aperçu.

**Confort**
- Interface sombre inspirée d'[ObsidianUI](https://www.obsidianui.dev/), pensée **mobile** (ouvre Frame depuis ton téléphone sur le même Wi-Fi).
- Chargement fluide : miniatures préparées en arrière plan, vidéos chargées seulement quand elles approchent.
- **Session X enregistrée** : tu te connectes une fois, tu restes connecté jusqu'à ce que tu cliques sur « Se déconnecter ».

| Bibliothèque | Visionneuse | Compte X |
|---|---|---|
| ![Bibliothèque](docs/img/library.png) | ![Visionneuse](docs/img/viewer.png) | ![Menu du compte](docs/img/account-menu.png) |

<p align="center"><img src="docs/img/mobile-home.png" width="240" alt="Mobile"> <img src="docs/img/mobile-library.png" width="240" alt="Mobile, bibliothèque"></p>

*Les captures utilisent des images de démonstration générées.*

## Installation

Prérequis : **Python 3.10 ou plus récent**. Testé sous Windows 10 ; Linux et macOS devraient fonctionner mais n'ont pas été testés.

```bash
git clone https://github.com/<ton-compte>/frame.git
cd frame
pip install -r requirements.txt
python server/frame_server.py          # puis ouvre http://localhost:8765
```

Raccourcis : `start.bat` (Windows, double-clic) ou `./start.sh` (Linux/macOS). Ils installent gallery-dl au premier lancement.

## Se connecter à X

Frame télécharge **avec ton propre compte X** : il lui faut deux cookies. Clique sur « Non connecté » en haut à droite → « Connecter mon compte X », puis colle `auth_token` et `ct0`. Le guide pas à pas est dans [docs/cookies.md](docs/cookies.md).

La session est enregistrée sur ton ordinateur (voir [Sécurité](#sécurité)) et reste active jusqu'à « Se déconnecter ».

## Utilisation

1. Choisis **Un post** ou **Un compte**, colle le lien, clique sur **Récupérer**.
2. Suis la file d'attente sous le formulaire.
3. Les médias apparaissent dans la **Bibliothèque** ; les comptes ont aussi leur **ZIP** à télécharger.

Les fichiers sont rangés dans `library/` :

```
library/
  <compte>-media/        # médias d'un compte
  <compte>-media.zip     # le ZIP du compte
  posts/<id-du-post>/    # posts téléchargés seuls
  .trash/                # corbeille locale
```

## Réglages

Tout est facultatif (variables d'environnement) :

| Variable | Défaut | Rôle |
|---|---|---|
| `FRAME_PORT` | `8765` | Port du serveur |
| `FRAME_HOST` | `127.0.0.1` | `0.0.0.0` pour l'ouvrir au réseau local (téléphone) — **lis la section Sécurité** |
| `FRAME_LIBRARY` | `./library` | Dossier des médias |
| `FRAME_CONFIG_DIR` | `%LOCALAPPDATA%\Frame` (Windows), `~/.config/frame` (sinon) | Session X et cache d'empreintes |

## Sécurité

- **Ta session X est un secret.** `auth_token` + `ct0` donnent accès à ton compte. Frame les enregistre en clair dans `x_cookies.json` du dossier de configuration (jamais dans le dépôt, jamais envoyés ailleurs que vers x.com par gallery-dl). Ne partage pas ce fichier ; « Se déconnecter » le supprime.
- **Frame n'a pas de mot de passe.** Par défaut il n'écoute que sur ta machine (`127.0.0.1`). Avec `FRAME_HOST=0.0.0.0`, **toute personne de ton réseau** peut voir ta bibliothèque et utiliser ta session X pour télécharger. À réserver à un Wi-Fi de confiance, jamais à Internet.
- Les liens acceptés sont limités à x.com / twitter.com / fxtwitter / vxtwitter ; l'accès aux fichiers est confiné à la bibliothèque ; le code du serveur n'est pas servi ; pas de liste de dossiers.
- Conseil : utilise un **compte secondaire** pour les gros téléchargements.

## Limites et avis

- Télécharger en masse peut **contrevenir aux conditions d'utilisation de X** et exposer ton compte à des limitations ou à une suspension. Tu es responsable de ton usage.
- Les contenus appartiennent à leurs auteurs : ne conserve et ne diffuse que ce que la loi et leurs droits t'autorisent.
- Frame dépend de gallery-dl et du fonctionnement actuel de X, qui change souvent : un téléchargement peut cesser de marcher jusqu'à une mise à jour de gallery-dl (`pip install -U gallery-dl`).
- Projet indépendant, non affilié à X Corp.

## Développement

```bash
python -m unittest discover -s tests
```

Structure : `server/frame_server.py` (serveur HTTP standard + file d'attente + gallery-dl), `web/` (HTML/CSS/JS sans framework ni étape de build), `tests/`, `docs/`. Voir [docs/architecture.md](docs/architecture.md).

## Licence

Aucune licence n'est encore choisie : tant qu'elle n'est pas ajoutée, tous droits réservés.
