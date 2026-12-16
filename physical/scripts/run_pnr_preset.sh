#!/usr/bin/env bash
# Run ORFS physical flow using our pre-synthesized Nangate45 netlist.
# Usage: run_pnr_preset.sh <polar_unrolled|polar_flex>
set -u
cd /work
D=${1:-polar_unrolled}
FLOW=/OpenROAD-flow-scripts/flow
DESIGN_HOME=/work/physical/designs
DESIGN_CONFIG=/work/physical/designs/nangate45/$D/config.mk
WORK_HOME=/work/physical/runs/$D
mkdir -p physical/reports
if [ "$D" = "polar_unrolled" ]; then
  DES=unrolled_decoder; NET=/work/synthesis/netlist/unrolled_decoder_synth.v; SDC=/work/constraints/unrolled.sdc
else
  DES=flex_decoder; NET=/work/synthesis/netlist/flex_decoder_synth.v; SDC=/work/constraints/flex.sdc
fi
if [ ! -s "$NET" ]; then echo "MISSING netlist $NET"; exit 1; fi
RES=$WORK_HOME/results/nangate45/$DES/base
mkdir -p "$RES"
# skip Yosys stages by providing synthesized netlist/SDC with fresh mtimes
touch "$RES/1_1_yosys_canonicalize.rtlil"
sleep 1
cp "$NET" "$RES/1_2_yosys.v"
cp "$SDC" "$RES/1_2_yosys.sdc"
touch "$RES/1_2_yosys.v" "$RES/1_2_yosys.sdc"
NUM_CORES=${NUM_CORES:-4}
LOG="physical/reports/${D}_orfs.log"
timeout ${PNR_TIMEOUT:-10800} make -C "$FLOW" DESIGN_HOME="$DESIGN_HOME" \
  DESIGN_CONFIG="$DESIGN_CONFIG" WORK_HOME="$WORK_HOME" NUM_CORES="$NUM_CORES" \
  synth floorplan place cts route finish > "$LOG" 2>&1
rc=$?
echo "ORFS_EXIT=$rc" >> "$LOG"
exit $rc
