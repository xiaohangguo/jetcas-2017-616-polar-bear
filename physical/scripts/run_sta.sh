#!/usr/bin/env bash
# Pre-layout STA on synthesized Nangate45 netlists (inside EDA container)
set -u
cd /work
LIB=/OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib
mkdir -p synthesis/reports
for d in flex unrolled; do
  if [ "$d" = "flex" ]; then
    DESIGN=flex_decoder
    NETLIST=synthesis/netlist/flex_decoder_synth.v
    SDC=constraints/flex.sdc
  else
    DESIGN=unrolled_decoder
    NETLIST=synthesis/netlist/unrolled_decoder_synth.v
    SDC=constraints/unrolled.sdc
  fi
  if [ ! -s "$NETLIST" ]; then echo "SKIP $d: missing $NETLIST"; continue; fi
  DESIGN=$DESIGN NETLIST=$NETLIST SDC=$SDC LIB=$LIB \
    RPT_PREFIX=synthesis/reports/${d}_sta \
    timeout 600 openroad -exit -no_init -no_splash physical/scripts/sta.tcl \
    > synthesis/reports/${d}_sta.log 2>&1
  echo "$d STA_EXIT=$?"
done
