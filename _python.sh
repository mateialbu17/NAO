#!/bin/bash
# Cauta un Python 3 si il pune in PYEXE.
# Pe macOS, "python" poate lipsi cu totul sau sa fie Python 2 vechi de sistem.

PYEXE=""
for CAND in python3.13 python3.12 python3.11 python3 python; do
    if command -v "$CAND" >/dev/null 2>&1; then
        if "$CAND" -c 'import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)' 2>/dev/null; then
            PYEXE="$CAND"
            break
        fi
    fi
done

# Instalarile Homebrew nu sunt mereu in PATH cand pornesti prin dublu-click.
if [ -z "$PYEXE" ]; then
    for CALE in /opt/homebrew/bin/python3 /usr/local/bin/python3 \
                /Library/Frameworks/Python.framework/Versions/Current/bin/python3; do
        if [ -x "$CALE" ] && "$CALE" -c 'import sys; sys.exit(0 if sys.version_info >= (3,8) else 1)' 2>/dev/null; then
            PYEXE="$CALE"
            break
        fi
    done
fi

if [ -z "$PYEXE" ]; then
    echo
    echo "============================================================"
    echo " Nu am gasit Python 3 pe acest Mac."
    echo "============================================================"
    echo
    echo " Ai doua variante:"
    echo
    echo "   A. Descarca de pe python.org (cel mai simplu)"
    echo "      1. Intra pe https://www.python.org/downloads/macos/"
    echo "      2. Ia 'macOS 64-bit universal2 installer'"
    echo "      3. Deschide fisierul .pkg si urmeaza pasii"
    echo
    echo "   B. Daca ai Homebrew:"
    echo "      brew install python"
    echo
    echo " Apoi inchide aceasta fereastra si incearca din nou."
    echo
    return 1 2>/dev/null || exit 1
fi
export PYEXE
