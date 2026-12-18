#!/usr/bin/env bash
set -euo pipefail

report_suffix=$1
shift

options=(--log-junit "junit-${report_suffix}.xml")
help=$("$@" --help)
if [[ "$help" == *--log-otr* ]]; then
    options+=(--log-otr "otr-${report_suffix}.xml")
fi

exec "$@" "${options[@]}"
