#!/bin/sh
set -eu

pasta_kit=$(CDPATH= cd -P "$(dirname "$0")" && pwd)
exec /bin/sh "$pasta_kit/Instalar-MCP-SGE.sh"
