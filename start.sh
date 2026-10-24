#!/bin/sh
cd "$(dirname "$0")"
[ -f config.ini ] || cp config.example.ini config.ini
exec python3 server.py --config config.ini
