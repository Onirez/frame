#!/usr/bin/env bash
# Usage : ./start.sh          -> demande le mode (P par défaut au bout de 6 s)
#         ./start.sh pc       -> cet ordinateur seulement, sans question
#         ./start.sh phone    -> ordinateur + téléphone, sans question
cd "$(dirname "$0")" || exit 1
FLAGS=""
case "$1" in
  phone|--phone) FLAGS="--phone" ;;
  pc) ;;
  *)
    clear 2>/dev/null
    B=$'\033[97;1m'; D=$'\033[90m'; R=$'\033[0m'
    printf '\n   %s╭↓╮  Frame%s\n   %s╰─╯%s  %sGarde tout. Télécharge mieux.%s\n\n   Comment veux-tu l'"'"'utiliser ?\n\n' "$B" "$R" "$B" "$R" "$D" "$R"
    printf '     %sP%s   Cet ordinateur seulement     %sle plus sûr · par défaut%s\n' "$B" "$R" "$D" "$R"
    printf '     %sT%s   Ordinateur + téléphone       %smême Wi-Fi · protégé par un mot de passe%s\n\n' "$B" "$R" "$D" "$R"
    read -r -t 6 -n 1 -p "   Ton choix (P ou T, P dans 6 s) : " choice
    printf '\n'
    case "$choice" in
      t|T)
        FLAGS="--phone"
        printf '\n   Mot de passe pour le téléphone :\n\n     %sEntrée%s   en générer un automatiquement   %srecommandé%s\n     %s-%s        aucun mot de passe               %sdéconseillé%s\n     %sou tape le tien puis Entrée%s\n\n' "$B" "$R" "$D" "$R" "$B" "$R" "$D" "$R" "$D" "$R"
        read -r -p "   > " PW
        if [ "$PW" = "-" ]; then FLAGS="--phone --no-password"; elif [ -n "$PW" ]; then export FRAME_PASSWORD="$PW"; fi
        ;;
    esac
    ;;
esac
python3 -c "import gallery_dl, PIL" 2>/dev/null || python3 -m pip install --user -r requirements.txt
command -v ffmpeg >/dev/null 2>&1 || echo "   (astuce : installe ffmpeg pour analyser aussi les vid�os similaires)"
exec python3 server/frame_server.py $FLAGS
