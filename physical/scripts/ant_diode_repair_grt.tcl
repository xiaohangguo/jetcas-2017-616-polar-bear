# POST_GLOBAL_ROUTE hook: diode-only antenna repair (no jumpers) so that the
# KLayout FreePDK45_drc.py full-net antenna check is satisfied by connected
# ANTENNA_X1 diodes on every violating net.
set ant_before [check_antennas]
puts "ANT_HOOK_GRT: violations_before=$ant_before"
set it 0
while { $it < 12 } {
  set nviol [check_antennas]
  if { $nviol == 0 } { break }
  if {[catch {repair_antennas ANTENNA_X1 -diode_only -iterations 5 -allow_congestion} err]} {
    puts "ANT_HOOK_GRT: repair_antennas error: $err"
    break
  }
  incr it
  puts "ANT_HOOK_GRT: iter $it complete"
}
set ant_after [check_antennas]
puts "ANT_HOOK_GRT: violations_after=$ant_after iters=$it"
write_guides $::env(RESULTS_DIR)/route.guide
