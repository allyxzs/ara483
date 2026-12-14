#!/bin/sh
# ARA 483 Extrator — lançador local (web em 127.0.0.1:4830 por padrão).
exec python3 "$(dirname "$0")/extrator.py" "$@"
