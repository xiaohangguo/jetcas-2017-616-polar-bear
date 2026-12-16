# POST_DETAIL_ROUTE hook: diode-only antenna repair + incremental detailed reroute
set all_args [list -output_drc $::env(REPORTS_DIR)/5_route_drc.rpt -output_maze $::env(RESULTS_DIR)/maze.log -droute_end_iter 64 -verbose 1 -drc_report_iter_step 5]
set it 0
while { $it < 6 } {
  set c [check_antennas]
  puts "ANT_HOOK_DRT: violations=$c iter=$it"
  if { $c == 0 } { break }
  if {[catch {repair_antennas ANTENNA_X1 -diode_only -iterations 5 -allow_congestion} err]} {
    puts "ANT_HOOK_DRT: repair error: $err"
    break
  }
  detailed_route {*}$all_args
  incr it
}
puts "ANT_HOOK_DRT: final violations=[check_antennas] iters=$it"
