#!/bin/sh
# Cheaper Claude-only arms, same harness as the opus baseline.
cd "$(dirname "$0")"
for rep in 1 2 3; do
  python3 -u pilot.py --model claude --claude-model sonnet --rep $rep 2>&1 | grep -E 'round|SUMMARY|Error'
  python3 -u pilot.py --model claude --claude-model opus --effort low --rep $rep 2>&1 | grep -E 'round|SUMMARY|Error'
  python3 -u pilot.py --model claude --claude-model haiku --rep $rep 2>&1 | grep -E 'round|SUMMARY|Error'
done
