# Sécurité

## Signaler une vulnérabilité

**Ne l'annonce pas dans une issue publique.** Utilise le signalement privé de GitHub :
[**Signaler une vulnérabilité**](https://github.com/Onirez/frame/security/advisories/new)
(onglet *Security* → *Report a vulnerability*). Seul le mainteneur voit le message.

Indique ce que tu as trouvé, comment le reproduire et l'impact possible. Je répondrai dès que possible.

## Ce qui compte comme faille

- Lecture ou écriture de fichiers en dehors de la bibliothèque (*path traversal*).
- Fuite ou exposition de la session X enregistrée (`x_cookies.json`).
- Exécution de code ou requêtes vers des adresses non prévues via un lien malveillant.
- Actions déclenchées à l'insu de l'utilisateur par un site tiers.

## Ce qui est connu et documenté

- Frame n'a **pas de mot de passe** : avec `FRAME_HOST=0.0.0.0`, tout le réseau local a accès. C'est décrit dans le README et ne s'expose pas à Internet.
- La session X est enregistrée en clair dans le dossier de configuration de l'utilisateur.

## Pense à ne pas publier

Si tu as publié par erreur tes cookies `auth_token` / `ct0`, **déconnecte-toi de X** (ou change ton mot de passe) : cela les invalide aussitôt.
