#!/usr/bin/env bash
# Run all directed + randomized RTL regression vectors inside the EDA container.
set -u
cd "$(cd "$(dirname "$0")/.." && pwd)"
mkdir -p sim results/logs
LOG=results/logs/regression.log
: > "$LOG"
pass=0; fail=0
echo "== Compile flex_decoder ==" | tee -a "$LOG"
iverilog -g2012 -o sim/flex.vvp rtl/flex_decoder.sv tb/tb_flex.sv 2>&1 | tee -a "$LOG" || exit 1
echo "== Compile unrolled_decoder ==" | tee -a "$LOG"
iverilog -g2012 -o sim/unr.vvp rtl/unrolled_decoder.sv tb/tb_unrolled.sv 2>&1 | tee -a "$LOG" || exit 1
for f in sim/vectors/case_*.txt sim/vectors/rand_*.txt; do
  [ -e "$f" ] || continue
  v=$(basename "$f" .txt)
  out=$(timeout 180 vvp sim/flex.vvp +VEC="$PWD/$f" 2>&1)
  res=$(echo "$out" | grep -E "RESULT|PASS|FAIL|MISMATCH|TIMEOUT" | tr '\n' ' ')
  echo "flex/$v: $res" | tee -a "$LOG"
  if echo "$out" | grep -q "^PASS"; then pass=$((pass+1)); else fail=$((fail+1)); fi
done
for f in sim/vectors/unr_*.txt; do
  [ -e "$f" ] || continue
  v=$(basename "$f" .txt)
  out=$(timeout 180 vvp sim/unr.vvp +VEC="$PWD/$f" 2>&1)
  res=$(echo "$out" | grep -E "RESULT|PASS|FAIL|MISMATCH|ERROR|TIMEOUT" | head -3 | tr '\n' ' ')
  lat=$(echo "$out" | grep -E "^FRAME 0 " | head -1)
  echo "unrolled/$v: $res $lat" | tee -a "$LOG"
  if echo "$out" | grep -q "^PASS"; then pass=$((pass+1)); else fail=$((fail+1)); fi
done
echo "SUMMARY pass=$pass fail=$fail" | tee -a "$LOG"
echo "{\"pass\": $pass, \"fail\": $fail}" > results/regression_summary.json
if [ "$fail" -ne 0 ]; then exit 1; fi
