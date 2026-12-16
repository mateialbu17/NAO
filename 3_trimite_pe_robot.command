#!/bin/bash
cd "$(dirname "$0")" || exit 1
source ./_python.sh || { echo; read -r -p "Apasa Enter ca sa inchizi..."; exit 1; }
echo
echo "  Robotul trebuie pornit si in aceeasi retea ca acest Mac."
echo "  IP-ul il afli apasand butonul de pe pieptul robotului."
echo
cd app || exit 1
"$PYEXE" deploy_robot.py "$@"
echo
read -r -p "Apasa Enter ca sa inchizi..."
