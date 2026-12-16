#!/usr/bin/env bash
set -u
cd /work
FLOW=/OpenROAD-flow-scripts/flow
DESIGN_HOME=/work/physical/designs
DESIGN_CONFIG=/work/physical/designs/nangate45/polar_unrolled/config.mk
WORK_HOME=/work/physical/runs/polar_unrolled
LOG="physical/reports/polar_unrolled_finish_eco.log"
COMMON="DESIGN_HOME=$DESIGN_HOME DESIGN_CONFIG=$DESIGN_CONFIG WORK_HOME=$WORK_HOME NUM_CORES=4"
{
  echo "=== FINISH AFTER ECO ==="
  timeout 7200 make -C "$FLOW" $COMMON route finish
  rc=$?; echo "FINISH_EXIT=$rc"
} > "$LOG" 2>&1
echo "FINISH_DONE rc=$rc"
