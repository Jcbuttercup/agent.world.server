#!/bin/bash
# Double-click to start Agent World and open it in your browser.
cd "$(dirname "$0")"
echo "Starting Agent World... your browser will open in a moment."
echo
if command -v python3 >/dev/null 2>&1; then
  python3 -m agentworld.server --open
else
  echo "Python isn't installed. Get it from https://www.python.org/downloads/ and double-click this file again."
  read -n 1 -s -r -p "Press any key to close."
fi
