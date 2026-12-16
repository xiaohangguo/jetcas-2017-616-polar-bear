# Post-route ECO: add 3 ANTENNA_X1 diodes on nets still failing the KLayout
# full-net antenna check (llr_in[961], llr_in[2588], llr_in[2537]).
set R /work/physical/runs/polar_unrolled/results/nangate45/unrolled_decoder/base
read_liberty /OpenROAD-flow-scripts/flow/platforms/nangate45/lib/NangateOpenCellLibrary_typical.lib
read_db $R/5_2_route.odb
read_sdc $R/5_2_route.sdc
puts "ECO_LOADED"
set blk [ord::get_db_block]
foreach {name net x y} {
  ANT_FIX_1 {llr_in[961]} 255.65 712.6
  ANT_FIX_2 {llr_in[2588]} 59.76 740.6
  ANT_FIX_3 {llr_in[2537]} 1040.16 834.4
} {
  make_instance $name ANTENNA_X1
  place_inst -name $name -location [list $x $y] -orientation R0 -cell ANTENNA_X1 -status PLACED
  connect_pin $net ${name}/A
  connect_pin VDD ${name}/VDD
  connect_pin VSS ${name}/VSS
  puts "ECO_ADDED $name -> $net at $x $y"
}
global_route -start_incremental
detailed_placement -quiet
check_placement -placeable -verbose
global_route -end_incremental -congestion_report_file /work/physical/runs/polar_unrolled/reports/nangate45/unrolled_decoder/base/congestion_post_eco.rpt
puts "ECO_ROUTED_GLOBAL"
detailed_placement -quiet
detailed_route -output_drc /work/physical/runs/polar_unrolled/reports/nangate45/unrolled_decoder/base/5_route_drc.rpt -output_maze /work/physical/runs/polar_unrolled/results/nangate45/unrolled_decoder/base/maze.log -droute_end_iter 64 -verbose 1 -drc_report_iter_step 5
puts "ECO_DETAILED_ROUTE_DONE"
set n [check_antennas]
puts "ECO_CHECK_ANTENNAS=$n"
foreach nn {llr_in[961] llr_in[2588] llr_in[2537]} {
  set net [$blk findNet $nn]
  set iters [$net getITerms]
  set nms {}
  foreach it $iters { lappend nms [[$it getInst] getName]/[[$it getMTerm] getName] }
  puts "ECO_NET $nn iters=$nms"
}
write_db $R/5_2_route.odb
puts "ECO_DONE"
