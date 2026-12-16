#!/usr/bin/env bash
# v3b: route+finish from patched 5_1_grt.odb (diode-only antenna repair, 270 preemptive margin)
set -u
cd /work
FLOW=/OpenROAD-flow-scripts/flow
DESIGN_HOME=/work/physical/designs
DESIGN_CONFIG=/work/physical/designs/nangate45/polar_unrolled/config.mk
WORK_HOME=/work/physical/runs/polar_unrolled
TECH=/work/physical/antenna/NangateOpenCellLibrary.tech.ant.lef
SC=/work/physical/antenna/NangateOpenCellLibrary.macro.ant.lef
LOG="physical/reports/polar_unrolled_ant3_orfs.log"
COMMON="DESIGN_HOME=$DESIGN_HOME DESIGN_CONFIG=$DESIGN_CONFIG WORK_HOME=$WORK_HOME NUM_CORES=4"
{
  echo "=== STAGE3: route finish (2 threads, diode-only post-DRT antenna repair) ==="
  timeout ${PNR_TIMEOUT:-18000} make -C "$FLOW" $COMMON TECH_LEF=$TECH SC_LEF=$SC \
    CAP_MARGIN=40 SKIP_ANTENNA_REPAIR_POST_DRT=1 \
    POST_DETAIL_ROUTE_TCL=/work/physical/scripts/ant_diode_repair_drt.tcl route finish
  rc=$?; echo "STAGE3_EXIT=$rc"; [ $rc -eq 0 ] || exit $rc
  echo "=== ALL STAGES OK ==="
} > "$LOG" 2>&1
echo "ANT3_ORFS_DONE rc=$rc"
