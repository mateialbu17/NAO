#!/bin/bash
cd "$(dirname "$0")" || exit 1
source ./_python.sh || { echo; read -r -p "Apasa Enter ca sa inchizi..."; exit 1; }
cd app || exit 1
"$PYEXE" deploy_robot.py --status
echo
read -r -p "Apasa Enter ca sa inchizi..."
