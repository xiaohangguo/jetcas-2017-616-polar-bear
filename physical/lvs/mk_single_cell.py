import klayout.db as db, sys
src = db.Layout(); src.read("/OpenROAD-flow-scripts/flow/platforms/nangate45/gds/NangateOpenCellLibrary.gds")
out = db.Layout(); out.dbu = src.dbu
cellname = sys.argv[1] if len(sys.argv) > 1 else "INV_X1"
sc = src.cell(cellname)
tc = out.create_cell(cellname)
# copy layer indices by matching info
for li in src.layer_indexes():
    info = src.get_info(li)
    oi = out.layer(info)
    for sh in sc.shapes(li).each():
        if sh.is_polygon():
            tc.shapes(oi).insert(sh.polygon)
        elif sh.is_box():
            tc.shapes(oi).insert(sh.box)
        elif sh.is_path():
            tc.shapes(oi).insert(sh.path)
        elif sh.is_text():
            tc.shapes(oi).insert(sh.text)
out.write(sys.argv[2] if len(sys.argv) > 2 else "/tmp/inv_test.gds")
print("wrote", cellname)
