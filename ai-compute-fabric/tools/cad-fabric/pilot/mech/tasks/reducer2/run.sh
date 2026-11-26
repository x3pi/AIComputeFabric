#!/bin/sh
# One group of arms on the two-stage task:  sh tasks/reducer2/run.sh <rep> "<pilot args>" ["<pilot args>" ...]
cd "$(dirname "$0")/../.."
rep=$1; shift
for arm in "$@"; do
  echo "== $arm"
  # shellcheck disable=SC2086
  python3 -u pilot.py --task reducer2 --rounds 10 --rep "$rep" $arm 2>&1 | grep -E '^round|SUMMARY|Error|stopped' | cut -c1-600
done
