# Contribuer à Frame

Merci de t'intéresser à Frame ! Les corrections, idées et améliorations sont les bienvenues.

## Avant de commencer

- **Un bug ?** Ouvre une [issue](https://github.com/Onirez/frame/issues/new/choose) avec le modèle « Signaler un bug ». Souvent, `pip install -U gallery-dl` suffit : X change régulièrement.
- **Une idée ?** Ouvre d'abord une issue pour en discuter avant de coder une grosse fonctionnalité.
- **Sécurité** : si tu trouves une faille (accès aux fichiers, fuite de la session X…), ne la publie pas dans une issue : utilise le [signalement privé](https://github.com/Onirez/frame/security/advisories/new) (voir [SECURITY.md](SECURITY.md)).
- **Jamais de cookies** (`auth_token`, `ct0`) dans une issue, une PR, un log ou une capture d'écran.

## Mettre en place

```bash
git clone https://github.com/Onirez/frame.git && cd frame
pip install -r requirements.txt
python server/frame_server.py        # http://localhost:8765
python -m unittest discover -s tests # les tests doivent passer
```

Les tests d'interface (glisser pour sélectionner, loader de la file, repli des miniatures, menu sur petit écran) tournent dans un vrai navigateur et sont **facultatifs** : sans Playwright ils sont simplement ignorés. Pour les lancer :

```bash
pip install -r requirements-dev.txt
python -m unittest tests.test_ui     # utilise Edge ou Chrome s'ils sont installés, sinon : playwright install chromium
```

Ils démarrent leur propre serveur sur un port libre, avec une bibliothèque de démonstration temporaire : tes médias et ta session ne sont pas touchés. Compte environ une minute.

Python 3.10+. Aucune étape de build : `web/` est du HTML/CSS/JS pur, rechargé en rafraîchissant la page (Ctrl+F5).

Pour tester sans toucher à tes vraies données, pointe Frame vers des dossiers temporaires :

```bash
FRAME_LIBRARY=/tmp/frame-lib FRAME_CONFIG_DIR=/tmp/frame-cfg FRAME_PORT=8800 python server/frame_server.py
```

## Où se trouve quoi

| Pour… | Regarde |
|---|---|
| un lien refusé / mal compris | `normalize_source` dans `server/frame_server.py` |
| la file d'attente, la pause entre comptes | `enqueue_download`, `queue_worker` |
| les messages de limite de débit X | `RateLimitHandler` |
| les doublons exacts | `find_duplicates` |
| les images / vidéos similaires | bloc « similarité » de `web/app.js` (`hashImage`, `areSimilar`…) |
| l'aspect | `web/styles.css` (variables en haut du fichier) |

Plus de détails dans [docs/architecture.md](docs/architecture.md).

## Règles du jeu

- **Petit et ciblé** : une PR = un sujet.
- **Pas de dépendance ni de framework en plus** sans discussion : Frame reste volontairement simple (Python standard + gallery-dl, front sans build).
- **Tests** : un comportement du serveur ajouté ou corrigé = un test dans `tests/`.
- **Interface en français** ; le code et les commentaires peuvent être en français ou en anglais, mais reste cohérent avec le fichier modifié.
- **Design** : sombre, sobre, pas de flou coûteux (la fluidité de la visionneuse compte). Joins une capture d'écran pour tout changement visuel, **avec des images de démonstration**, jamais de vrais médias.
- **Mobile** : vérifie que ça reste utilisable sur un petit écran.

## Proposer ta modification

1. *Fork* du dépôt, puis une branche : `git checkout -b ma-correction`
2. Tes changements + tests, puis `python -m unittest discover -s tests`
3. Ouvre une *Pull Request* en remplissant le modèle.

En contribuant, tu acceptes que ton code soit publié sous la [licence MIT](LICENSE) du projet.
