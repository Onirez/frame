#!/usr/bin/env sh
# Lance Frame (http://localhost:8765). Installe gallery-dl au premier lancement.
cd "$(dirname "$0")" || exit 1
python3 -c "import gallery_dl" 2>/dev/null || python3 -m pip install --user -r requirements.txt
exec python3 server/frame_server.py
