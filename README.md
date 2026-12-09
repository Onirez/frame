<p align="center">
  <img src="docs/img/logo.svg" width="84" alt="Logo Frame">
</p>

<h1 align="center">Frame — Twitter / X Media Downloader</h1>

<p align="center">
  <b>Télécharge les photos et vidéos de Twitter (X) en qualité maximale.</b><br>
  Un post ou un compte entier, avec file d'attente, détection des doublons<br>
  et bibliothèque locale. Gratuit, open source, 100 % sur ton ordinateur.
</p>

<p align="center"><i>🇬🇧 <a href="#english">English summary below</a></i></p>

<p align="center">
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776AB?logo=python&logoColor=white&labelColor=0f0f0f">
  <img alt="Propulsé par gallery-dl" src="https://img.shields.io/badge/propuls%C3%A9%20par-gallery--dl-22c55e?labelColor=0f0f0f">
  <img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-22c55e?labelColor=0f0f0f">
  <img alt="100 % local" src="https://img.shields.io/badge/donn%C3%A9es-100%20%25%20locales-a1a1a1?labelColor=0f0f0f">
  <img alt="Aucun framework" src="https://img.shields.io/badge/front-sans%20framework-a1a1a1?labelColor=0f0f0f">
</p>

<p align="center">
  <a href="#installation">Installation</a> ·
  <a href="#fonctionnalités">Fonctionnalités</a> ·
  <a href="docs/cookies.md">Connexion à X</a> ·
  <a href="#sécurité">Sécurité</a> ·
  <a href="https://github.com/Onirez/frame/blob/main/docs/architecture.md">Architecture</a>
</p>

![Accueil de Frame](https://raw.githubusercontent.com/Onirez/frame/main/docs/img/home.png)

## En bref

**Frame est un téléchargeur de vidéos et d'images Twitter / X** : colle le lien d'un tweet ou d'un profil, il télécharge les médias en meilleure qualité et les range pour toi. Il tourne **sur ton ordinateur** (un serveur Python et une page web, sans compte ni cloud) et utilise [gallery-dl](https://github.com/mikf/gallery-dl) pour parler à X. Tes fichiers et ta session ne quittent jamais ta machine.

- **Télécharge** un post ou un compte entier, avec file d'attente et gestion des limites de X.
- **Range** : doublons exacts, images et vidéos *similaires* (ré-encodées, recompressées), tris, corbeille locale.
- **Regarde** : visionneuse fluide, zoom, gestes tactiles, utilisable depuis ton téléphone.

### Démarrage en 30 secondes

```bash
git clone https://github.com/Onirez/frame.git && cd frame
pip install -r requirements.txt
python server/frame_server.py        # puis ouvre http://localhost:8765
# pour l'utiliser aussi depuis un téléphone : ajoute --phone (voir plus bas)
```

Clique sur **Non connecté → Connecter mon compte X**, colle tes deux cookies ([comment faire](docs/cookies.md)), colle un lien : c'est parti.

## Fonctionnalités

**Télécharger**
- Un **post** (photos et vidéos séparées) ou un **compte entier** (tous les médias du profil, regroupés dans un seul ZIP, quelle que soit sa taille).
- **Meilleure qualité disponible** (`size: orig`, vidéos comprises).
- **File d'attente** : colle autant de liens que tu veux, ils sont traités un par un ; tu peux retirer un lien en attente.
- **Pause de 10 s entre deux comptes** pour espacer les requêtes vers X.
- **Limites de débit de X expliquées** : quand X ralentit les requêtes, la page affiche « Limite de X atteinte · reprise automatique dans… » au lieu de sembler bloquée.

**Ranger et nettoyer**
- Bibliothèque avec filtres (images / vidéos), **tris** (posts récents, derniers téléchargés, poids…), sélection multiple (**glisse la souris** sur les miniatures pour en sélectionner plusieurs d'un coup, `Échap` annule), suppression vers une **corbeille locale** (`.trash`, rien n'est perdu définitivement).
- **Doublons exacts** détectés côté serveur (taille → échantillon → SHA-256, avec cache), avec un bouton « Nettoyer les doublons » qui garde un exemplaire par groupe.
- **Images et vidéos similaires** (ré-encodées, recompressées, redimensionnées) détectées par empreinte perceptuelle, en tâche de fond (par le serveur si Pillow est installé, sinon par ton navigateur) ; « Nettoyer les similaires » garde la meilleure qualité.
- **Visionneuse** plein écran : zoom, navigation clavier et tactile (glisser pour changer de média ou fermer), suppression depuis l'aperçu.

**Confort**
- Interface sombre inspirée d'[ObsidianUI](https://www.obsidianui.dev/), pensée **mobile** (ouvre Frame depuis ton téléphone sur le même Wi-Fi).
- Chargement fluide : le serveur fabrique une petite **miniature JPEG** par média (Pillow pour les images, ffmpeg pour les vidéos), mise en cache ; la grille ne charge plus les fichiers originaux. Si une miniature est impossible (format illisible), l'original s'affiche à la place.
- **Mot de passe pour le téléphone** : en mode téléphone, Frame se protège automatiquement (mot de passe généré, page de déverrouillage, blocage anti-devinette).
- **Session X enregistrée** : tu te connectes une fois, tu restes connecté jusqu'à ce que tu cliques sur « Se déconnecter ».

| Bibliothèque | Visionneuse | Compte X |
|---|---|---|
| ![Bibliothèque](https://raw.githubusercontent.com/Onirez/frame/main/docs/img/library.png) | ![Visionneuse](https://raw.githubusercontent.com/Onirez/frame/main/docs/img/viewer.png) | ![Menu du compte](https://raw.githubusercontent.com/Onirez/frame/main/docs/img/account-menu.png) |

<p align="center"><img src="https://raw.githubusercontent.com/Onirez/frame/main/docs/img/mobile-login.png" width="220" alt="Déverrouillage par mot de passe"> <img src="https://raw.githubusercontent.com/Onirez/frame/main/docs/img/mobile-home.png" width="220" alt="Mobile"> <img src="https://raw.githubusercontent.com/Onirez/frame/main/docs/img/mobile-library.png" width="220" alt="Mobile, bibliothèque"></p>

**Le terminal** reprend la même direction artistique : choix « ordinateur seulement » ou « ordinateur + téléphone », puis les adresses et le mot de passe quand le téléphone est activé.

![Terminal de Frame](https://raw.githubusercontent.com/Onirez/frame/main/docs/img/terminal.png)

*Les captures utilisent des images de démonstration générées ; celle du terminal est une reproduction fidèle des couleurs et du texte réellement affichés.*

## Installation

Prérequis : **Python 3.10 ou plus récent**. Testé sous Windows 10 ; Linux et macOS devraient fonctionner mais n'ont pas été testés.

```bash
git clone https://github.com/Onirez/frame.git
cd frame
pip install -r requirements.txt
python server/frame_server.py          # puis ouvre http://localhost:8765
```

Raccourci : `start.bat` (Windows, double-clic) ou `./start.sh` (Linux/macOS). Il installe gallery-dl au premier lancement, puis te demande si tu l'utilises **sur cet ordinateur seulement** (par défaut) ou **aussi depuis un téléphone** ([détails](#utiliser-frame-sur-téléphone)).

## Se connecter à X

Frame télécharge **avec ton propre compte X** : il lui faut deux cookies. Clique sur « Non connecté » en haut à droite → « Connecter mon compte X », puis colle `auth_token` et `ct0`. Le guide pas à pas est dans [docs/cookies.md](docs/cookies.md).

La session est enregistrée sur ton ordinateur (voir [Sécurité](#sécurité)) et reste active jusqu'à « Se déconnecter ».

## Utiliser Frame sur téléphone

L'interface est pensée pour le mobile (visionneuse plein écran, gestes tactiles, barre de sélection). Le serveur tourne sur ton PC, le téléphone n'est qu'un écran :

1. Lance `start.bat` (Windows) ou `./start.sh` (Linux/macOS) et choisis **T** (ordinateur + téléphone), puis un mot de passe : **Entrée** pour en générer un (recommandé), ou tape le tien. Pour sauter les questions : `start.bat phone` / `./start.sh phone`. Sans le script : `python server/frame_server.py --phone`.
2. Le terminal affiche l'adresse à ouvrir, par exemple :
   ```
   Ordinateur   http://localhost:8765
   Téléphone    http://192.168.0.146:8765
   Mot de passe  K7QM-X2PD
   ```
3. Tape l'adresse « Téléphone » dans le navigateur du téléphone (**même Wi-Fi que le PC**, pas en 4G/5G), puis le mot de passe sur la page de déverrouillage. Le téléphone reste connecté 30 jours ; **Verrouiller Frame** (menu du compte) le redéconnecte. Tu peux « Ajouter à l'écran d'accueil » pour l'avoir comme une appli.

Si la page ne s'ouvre pas :
- **Pare-feu Windows** : au premier lancement, accepte Python sur les **réseaux privés** (sinon : Paramètres → Pare-feu → Autoriser une application → Python).
- **Plusieurs adresses affichées** (VPN, plusieurs cartes réseau) : essaie-les ; en général celle en `192.168.x.x`.
- Le PC doit rester allumé et Frame lancé. L'adresse peut changer si ton routeur en attribue une autre au PC.
- Certains Wi-Fi invités ou publics isolent les appareils entre eux : ça ne marchera pas dessus.

> 🔒 En mode téléphone, **un mot de passe est demandé à tous les appareils sauf ce PC** (généré automatiquement si tu n'en choisis pas). Il change à chaque lancement quand il est généré, ce qui déconnecte les anciens appareils. Voir [Sécurité](#sécurité) pour les limites.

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

**Nom des médias** : `<id du post>_<n°>_@<auteur>_<AAAA-MM-JJ>.<ext>`, par exemple `2130270043657449625_1_@ripuripuru_2026-01-01.mp4`. L'identifiant du post reste en tête : le tri « posts récents » et la détection de doublons s'appuient dessus. La date est au format ISO (UTC), donc l'ordre alphabétique est chronologique. Avant de télécharger un compte, Frame renomme au nouveau format les anciens fichiers `<id>_<n°>.<ext>` de son dossier (la date se déduit de l'identifiant), pour que gallery-dl ne les retélécharge pas.

**Ajouter des fichiers à la main** : la bibliothèque affiche les médias qui se trouvent **dans des dossiers** (par exemple `library/mon-dossier-media/`). Frame n'ouvre pas les archives : un `.zip` posé dans `library/` n'y fait apparaître que sa carte de téléchargement (si son nom est de la forme `<compte>-media.zip`), jamais son contenu. Extrais d'abord l'archive dans un dossier.
## Réglages

Tout est facultatif (variables d'environnement) :

| Variable | Défaut | Rôle |
|---|---|---|
| `FRAME_PORT` | `8765` | Port du serveur |
| `FRAME_PASSWORD` | généré | Mot de passe demandé aux autres appareils en mode téléphone (équivalent de `--password`) |
| `FRAME_NO_PASSWORD` | — | `1` pour désactiver le mot de passe (déconseillé ; équivalent de `--no-password`) |
| `FRAME_HOST` | `127.0.0.1` | `0.0.0.0` pour l'ouvrir au réseau local (téléphone) ; équivalent de l'option `--phone` — **lis la section Sécurité** |
| `FRAME_LIBRARY` | `./library` | Dossier des médias |
| `FRAME_CONFIG_DIR` | `%LOCALAPPDATA%\Frame` (Windows), `~/.config/frame` (sinon) | Session X, cache d'empreintes et miniatures (`thumbs/`, sans risque à vider ; les miniatures inutilisées depuis 30 jours sont supprimées au démarrage) |

## Sécurité

- **Ta session X est un secret.** `auth_token` + `ct0` donnent accès à ton compte. Frame les enregistre en clair dans `x_cookies.json` du dossier de configuration (jamais dans le dépôt, jamais envoyés ailleurs que vers x.com par gallery-dl). Ne partage pas ce fichier ; « Se déconnecter » le supprime.
- **Réseau local.** Par défaut Frame n'écoute que sur ta machine (`127.0.0.1`). En mode téléphone (`--phone` / `FRAME_HOST=0.0.0.0`), tout est protégé par un **mot de passe** : sans lui, les autres appareils ne voient que la page de déverrouillage ; ce PC n'en a pas besoin. Le mot de passe est généré (`XXXX-XXXX`, ~40 bits) sauf si tu en choisis un, comparé en temps constant, et **5 mauvais essais bloquent l'adresse** pendant un délai qui s'allonge (30 s, 1 min, 2 min… jusqu'à 15 min). La connexion mémorise l'appareil 30 jours (cookie `HttpOnly`, `SameSite=Strict`, jeton aléatoire gardé en mémoire : il disparaît à l'arrêt de Frame).
- **Limites à connaître** : la connexion n'est **pas chiffrée** (HTTP, pas HTTPS) — quelqu'un qui écoute le Wi-Fi pourrait lire le mot de passe au moment où tu le tapes. Frame est conçu pour un **réseau domestique de confiance**, jamais pour Internet. Utilise `--no-password` seulement sur un réseau que tu maîtrises entièrement.
- Les liens acceptés sont limités à x.com / twitter.com / fxtwitter / vxtwitter ; l'accès aux fichiers est confiné à la bibliothèque ; le code du serveur n'est pas servi ; pas de liste de dossiers.
- Conseil : utilise un **compte secondaire** pour les gros téléchargements.

## Limites et avis

- Télécharger en masse peut **contrevenir aux conditions d'utilisation de X** et exposer ton compte à des limitations ou à une suspension. Tu es responsable de ton usage.
- Les contenus appartiennent à leurs auteurs : ne conserve et ne diffuse que ce que la loi et leurs droits t'autorisent.
- **Pillow et ffmpeg (optionnels) :** avec Pillow (installé automatiquement par `start.bat` / `start.sh`), Frame fabrique les miniatures des images et calcule leurs empreintes de similarité en arrière-plan, prêtes sur tous les appareils ; avec en plus `ffmpeg` dans le PATH, il fait de même pour les vidéos. Sans Pillow, la grille charge les fichiers originaux et c'est le navigateur qui analyse les similaires, pendant que la page est ouverte.
- Frame dépend de gallery-dl et du fonctionnement actuel de X, qui change souvent : un téléchargement peut cesser de marcher jusqu'à une mise à jour de gallery-dl (`pip install -U gallery-dl`).
- Projet indépendant, non affilié à X Corp.

## Développement

Les contributions sont les bienvenues : voir [CONTRIBUTING.md](https://github.com/Onirez/frame/blob/main/CONTRIBUTING.md). Un bug ? [Ouvre une issue](https://github.com/Onirez/frame/issues/new/choose).

Structure : `server/frame_server.py` (serveur HTTP standard + file d'attente + gallery-dl), `web/` (HTML/CSS/JS sans framework ni étape de build), `docs/`. Voir [docs/architecture.md](https://github.com/Onirez/frame/blob/main/docs/architecture.md).

## English

**Frame is a free, self-hosted Twitter / X media downloader.** Paste a tweet or profile link and it downloads the original-quality photos and videos (bulk download of a whole account as a single ZIP), with a download queue, rate-limit handling, and a local library that finds **exact duplicates** and **similar (re-encoded) images and videos**. Built on [gallery-dl](https://github.com/mikf/gallery-dl), it runs entirely on your own computer: a small Python server and a dependency-free web UI (mobile friendly). You sign in once with your own X session cookies; nothing is sent anywhere except to x.com.

```bash
git clone https://github.com/Onirez/frame.git && cd frame
pip install -r requirements.txt
python server/frame_server.py        # then open http://localhost:8765
```

*The interface is currently in French. Keywords: twitter video downloader, x.com media downloader, download twitter images, bulk twitter downloader, tweet media saver, gallery-dl GUI.*

## Licence

[MIT](LICENSE) : tu peux utiliser, modifier et redistribuer Frame librement, en conservant la mention de copyright. Fourni sans garantie.
