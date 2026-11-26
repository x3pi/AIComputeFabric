#!/bin/sh
# Qwen adapts the strong model's design to three new duties; a strong model advises only when Qwen is stuck.
# Starts after the process given as $1 has ended, so the shared engine serves one pilot run at a time.
cd "$(dirname "$0")"
[ -n "$1" ] && tail --pid="$1" -f /dev/null
for v in v1 v2 v3; do
  echo "== $v"
  python3 -u pilot.py --task reducer2_$v --model qwen --seed tasks/reducer2/seed_opus.py --check-feedback --advisor opus --stall 2 --max-advice 3 --rounds 10 --rep 1 2>&1 | grep -E 'round|advice|SUMMARY|Error|stopped' | cut -c1-500
done
