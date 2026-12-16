# Post-route STA + SDF generation from the final routed ODB/SPEF.
set base /work/physical/runs/polar_unrolled/results/nangate45/unrolled_decoder/base
set outdir /work/physical/reports/postroute
file mkdir $outdir
read_liberty /OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib
read_db $base/6_final.odb
read_sdc $base/6_final.sdc
read_spef $base/6_final.spef
set_propagated_clock [all_clocks]
puts "=== WORST SLACK ==="
report_worst_slack -max
report_worst_slack -min
report_tns
report_wns
puts "=== CHECK TYPES ==="
report_check_types -max_slew -max_capacitance -max_fanout -violators
puts "=== CHECK SETUP ==="
report_checks -path_delay max
puts "=== CHECK HOLD ==="
report_checks -path_delay min
puts "=== POWER ==="
report_power
puts "=== WRITE SDF ==="
write_sdf -digits 5 $outdir/unrolled_routed.sdf
puts "SDF_DONE"
