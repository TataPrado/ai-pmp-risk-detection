#!/bin/sh
# Roda baseline e agentes para um modelo, com log sem buffer. Retoma de onde parou.
# Uso: sh scripts/run_all.sh <modelo> <limite>
M=$1; N=$2; P=".venv/bin/python -u"
mkdir -p results/FLINK/logs
$P scripts/04_baseline.py --model "$M" --limit "$N" && $P scripts/06_agents.py --model "$M" --limit "$N"
