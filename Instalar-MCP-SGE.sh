#!/bin/sh
set -eu

pasta_kit=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
if ! command -v python3 >/dev/null 2>&1; then
    printf '%s\n' 'Instale o Python 3.11 ou superior e execute o instalador novamente.' >&2
    exit 1
fi

exec python3 "$pasta_kit/instalar.py"
