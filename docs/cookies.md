# Trouver `auth_token` et `ct0`

Frame utilise deux cookies de ta session X. Tu les copies **une seule fois**.

1. Ouvre **x.com** dans ton navigateur et connecte-toi.
2. Ouvre les outils de développement : **F12** (ou clic droit → *Inspecter*).
3. Va dans l'onglet :
   - **Application** (Chrome, Edge, Brave) → *Stockage* → **Cookies** → `https://x.com`
   - **Stockage** (Firefox) → **Cookies** → `https://x.com`
4. Copie la **valeur** de :
   - `auth_token` — 40 caractères hexadécimaux (`0-9`, `a-f`)
   - `ct0` — une longue chaîne de lettres et chiffres (32 à 256 caractères)
5. Dans Frame : **Non connecté ▾ → Connecter mon compte X**, colle les deux valeurs, **Connecter**.

## Bon à savoir

- Si tu te déconnectes de X dans le navigateur, ou changes ton mot de passe, ces cookies deviennent invalides : reconnecte-toi dans Frame avec les nouveaux.
- Une fenêtre de navigation privée donne des cookies indépendants de ton navigateur principal, ce qui évite qu'une déconnexion accidentelle coupe Frame.
- **Ne partage jamais ces valeurs** : elles donnent accès à ton compte.
- Pour te déconnecter de Frame : **Compte connecté ▾ → Se déconnecter** (supprime le fichier `x_cookies.json`).
