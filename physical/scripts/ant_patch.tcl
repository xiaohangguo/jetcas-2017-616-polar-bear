# Apply Nangate45 antenna attributes to the currently loaded OpenDB.
# Derived from GDS by physical/scripts/gen_antenna_lef.py (physical/antenna/*.tsv).
proc ant_patch_apply {{ant_dir /work/physical/antenna}} {
  set db [ord::get_db]
  set tech [ord::get_db_tech]
  foreach lname {metal1 metal2 metal3 metal4 metal5 metal6 metal7 metal8 metal9 metal10} {
    set l [$tech findLayer $lname]
    if {$l eq "NULL"} { continue }
    set ar [$l getDefaultAntennaRule]
    if {$ar eq "NULL"} { set ar [$l createDefaultAntennaRule] }
    $ar setPAR 300.0
  }
  proc ant_patch_load_tsv {path} {
    set fh [open $path r]
    set rows {}
    while {[gets $fh line] >= 0} {
      set line [string trim $line]
      if {$line eq ""} continue
      lappend rows [split $line "\t"]
    }
    close $fh
    return $rows
  }
  set ng 0
  foreach row [ant_patch_load_tsv $ant_dir/gate_area.tsv] {
    lassign $row macro pin area
    set m [$db findMaster $macro]
    if {$m eq "NULL"} continue
    set mt [$m findMTerm $pin]
    if {$mt eq "NULL"} continue
    set dm [$mt getDefaultAntennaModel]
    if {$dm eq "NULL"} { set dm [$mt createDefaultAntennaModel] }
    $dm addGateAreaEntry $area
    incr ng
  }
  set nd 0
  foreach row [ant_patch_load_tsv $ant_dir/diff_area.tsv] {
    lassign $row macro pin area
    set m [$db findMaster $macro]
    if {$m eq "NULL"} continue
    set mt [$m findMTerm $pin]
    if {$mt eq "NULL"} continue
    $mt addDiffAreaEntry $area
    incr nd
  }
  puts "ANT_PATCH: PAR=300 on 10 metals, gate_entries=$ng diff_entries=$nd"
}
