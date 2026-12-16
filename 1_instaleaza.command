#!/bin/bash
cd "$(dirname "$0")" || exit 1
source ./_python.sh || { echo; read -r -p "Apasa Enter ca sa inchizi..."; exit 1; }

APP="/Applications/NAO Commander.app"
# fisiere ramase de la o instalare facuta cu sudo (apartin lui root): fara
# parola nu se pot inlocui, deci cerem parola si le dam inapoi contului tau
STRAINE=""
[ -d "$APP" ] && STRAINE="$(find "$APP" ! -user "$(id -un)" -print -quit 2>/dev/null)"
if [ ! -w /Applications ] || [ -n "$STRAINE" ]; then
    echo
    echo "  Instalarea in /Applications are nevoie de parola ta de Mac."
    echo
    cd app || exit 1
    # HOME ramane al tau, ca setarile si cheile sa ajunga in dosarul tau,
    # nu in cel al lui root; apoi iti dam inapoi dreptul asupra lor.
    sudo -E env HOME="$HOME" "$PYEXE" instalare.py
    DATE="$HOME/Library/Application Support/NAO Commander"
    [ -d "$DATE" ] && sudo chown -R "$(id -un)" "$DATE"
    [ -d "$APP" ] && sudo chown -R "$(id -un)" "$APP"
else
    cd app || exit 1
    "$PYEXE" instalare.py
fi
echo
read -r -p "Apasa Enter ca sa inchizi..."
