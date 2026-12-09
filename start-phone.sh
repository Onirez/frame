#!/usr/bin/env sh
# Comme start.sh, mais Frame est aussi accessible depuis un téléphone du même Wi-Fi (l'adresse s'affiche au démarrage).
cd "$(dirname "$0")" || exit 1
python3 -c "import gallery_dl" 2>/dev/null || python3 -m pip install --user -r requirements.txt
exec python3 server/frame_server.py --phone
