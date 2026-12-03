#!/bin/sh
# macOS / Linux:  sh run.sh
cd "$(dirname "$0")/backend" || exit 1
python3 -m pip install -r requirements.txt
python3 app.py
