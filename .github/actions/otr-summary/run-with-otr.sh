#!/usr/bin/env bash
set -euo pipefail

report_suffix=$1
shift

help=$("$@" --help)
if [[ "$help" == *--log-otr* ]]; then
    exec "$@" --log-otr "otr-${report_suffix}.xml"
fi

exec "$@" --log-junit "junit-${report_suffix}.xml"
