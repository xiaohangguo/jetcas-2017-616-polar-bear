# Pre-emptively insert diodes on nets with partial antenna ratio > 270 (10% safety
# margin below the 300:1 KLayout rule) to cover detailed-route area growth.
set base /work/physical/runs/polar_unrolled/results/nangate45/unrolled_decoder/base
read_db $base/5_1_grt.odb
set tech [ord::get_db_tech]
foreach lname {metal1 metal2 metal3 metal4 metal5 metal6 metal7 metal8 metal9 metal10} {
  set l [$tech findLayer $lname]
  if {$l eq "NULL"} continue
  set ar [$l getDefaultAntennaRule]
  if {$ar eq "NULL"} { set ar [$l createDefaultAntennaRule] }
  $ar setPAR 270.0
}
puts "PREEMPT_BEFORE=[check_antennas]"
set it 0
while { $it < 12 } {
  set c [check_antennas]
  if { $c == 0 } break
  if {[catch {repair_antennas ANTENNA_X1 -diode_only -iterations 5 -allow_congestion} err]} {
    puts "PREEMPT_ERR: $err"; break
  }
  incr it
  puts "PREEMPT_ITER $it"
}
puts "PREEMPT_AFTER_270=[check_antennas]"
foreach lname {metal1 metal2 metal3 metal4 metal5 metal6 metal7 metal8 metal9 metal10} {
  set l [$tech findLayer $lname]
  if {$l eq "NULL"} continue
  set ar [$l getDefaultAntennaRule]
  $ar setPAR 300.0
}
puts "PREEMPT_AFTER_300=[check_antennas]"
write_guides $::env(RESULTS_DIR)/route.guide
write_db $base/5_1_grt.odb
puts "PREEMPT_DONE"
