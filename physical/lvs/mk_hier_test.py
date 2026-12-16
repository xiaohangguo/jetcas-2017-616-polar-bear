import klayout.db as db, sys
# Build small hierarchical design: 2x INV_X1 with top-level metal1 wiring and labels
src = db.Layout(); src.read("/OpenROAD-flow-scripts/flow/platforms/nangate45/gds/NangateOpenCellLibrary.gds")
out = db.Layout(); out.dbu = src.dbu
def copy_cell(name, newname=None):
    sc = src.cell(name)
    tc = out.create_cell(newname or name)
    for li in src.layer_indexes():
        info = src.get_info(li)
        oi = out.layer(info)
        for sh in sc.shapes(li).each():
            if sh.is_polygon(): tc.shapes(oi).insert(sh.polygon)
            elif sh.is_box(): tc.shapes(oi).insert(sh.box)
            elif sh.is_path(): tc.shapes(oi).insert(sh.path)
            elif sh.is_text(): tc.shapes(oi).insert(sh.text)
    return tc
inv = copy_cell("INV_X1")
top = out.create_cell("top")
m1 = out.layer(11,0)
d1 = out.layer(11,0) # same datatype; text on 11/0
# INV_X1 size 0.38 x 1.4. Place inst1 at (0,0), inst2 at (1.0,0)
p1 = db.DCellInstArray(inv.cell_index(), db.DTrans(db.DTrans.R0, 0.0, 0.0))
p2 = db.DCellInstArray(inv.cell_index(), db.DTrans(db.DTrans.R0, 1.0, 0.0))
top.insert(p1); top.insert(p2)
# Pin geometry of INV_X1 (from LEF, um):
# A: 0.06..0.165 x 0.525..0.7 ; ZN: 0.23..0.325 x 0.15..1.25 ; VDD: 0..0.38 x 1.315..1.485 ; VSS: 0..0.38 x -0.085..0.085
def dbox(x1,y1,x2,y2):
    return db.Box(int(round(x1*10000)),int(round(y1*10000)),int(round(x2*10000)),int(round(y2*10000)))
# wires:
# IN label on inst1 A
top.shapes(m1).insert(db.Text("IN", db.Trans(0, 1125, 6125)))
# mid: inst1 ZN (x 0.23..0.325) to inst2 A (x 1.06..1.165) y 0.6
top.shapes(m1).insert(dbox(0.23,0.55,1.165,0.65))
# OUT label on inst2 ZN (x 1.23..1.325 y 0.7)
top.shapes(m1).insert(db.Text("OUT", db.Trans(0, 12750, 7000)))
# VDD rail: y 1.315..1.485 across both, connect VDD pins; label VDD
top.shapes(m1).insert(dbox(0.0,1.315,1.38,1.485))
top.shapes(m1).insert(db.Text("VDD", db.Trans(0, 5000, 14000)))
# VSS rail: y -0.085..0.085 across; label VSS
top.shapes(m1).insert(dbox(0.0,-0.085,1.38,0.085))
top.shapes(m1).insert(db.Text("VSS", db.Trans(0, 5000, 0)))
out.write("/tmp/hier_test.gds")
with open("/tmp/hier_test.cdl","w") as f:
    f.write("""* test top
.SUBCKT INV_X1 A ZN VDD VSS
M_i_0 ZN A VSS VSS NMOS_VTL W=0.415000U L=0.050000U
M_i_1 ZN A VDD VDD PMOS_VTL W=0.630000U L=0.050000U
.ENDS
.SUBCKT top IN OUT VDD VSS
X1 IN mid VDD VSS INV_X1
X2 mid OUT VDD VSS INV_X1
.ENDS
""")
print("wrote hier test")
