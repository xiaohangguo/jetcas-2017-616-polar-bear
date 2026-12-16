# Pre-layout synthesis-netlist STA with OpenROAD's embedded OpenSTA
# Env: DESIGN, NETLIST, SDC, LIB, RPT_PREFIX
set design $::env(DESIGN)
set netlist $::env(NETLIST)
set sdc $::env(SDC)
set lib $::env(LIB)
set pref $::env(RPT_PREFIX)

read_lef /OpenROAD-flow-scripts/flow/platforms/nangate45/lef/NangateOpenCellLibrary.tech.lef
read_lef /OpenROAD-flow-scripts/flow/platforms/nangate45/lef/NangateOpenCellLibrary.macro.mod.lef
read_liberty $lib
read_verilog $netlist
link_design $design
read_sdc $sdc
report_checks -fields {slew cap input_pins nets fanout} -digits 4 > ${pref}_setup.rpt
report_checks -path_delay min -fields {slew cap input_pins nets} -digits 4 > ${pref}_hold.rpt
report_wns > ${pref}_wns.rpt
report_tns > ${pref}_tns.rpt
report_worst_slack -max > ${pref}_wslack_max.rpt
report_worst_slack -min > ${pref}_wslack_min.rpt
check_setup -verbose > ${pref}_check_setup.rpt
report_design_area > ${pref}_area.rpt
report_power > ${pref}_power.rpt
puts "STA_DONE"
if {[catch {set mp [sta::find_clk_min_period [get_clocks clk]]; puts "MIN_CLK_PERIOD_NS $mp"} err]} {
  puts "min_period_query_failed: $err"
}
if {[catch {report_clock_min_period > ${pref}_minperiod.rpt} err]} {
  puts "report_clock_min_period_failed: $err"
}
