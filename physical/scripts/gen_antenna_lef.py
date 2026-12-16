#!/usr/bin/env python3
"""Derive LEF antenna attributes for the Nangate45 library from GDS geometry.

For every standard-cell pin, computes:
  - gate area: area of (poly & active) electrically connected to the pin
    via contact + metal1 (only INPUT/CLOCK pins).
  - diff area: area of diode diffusion (nplus & active - nwell) connected
    to the pin (as used by the FreePDK45_drc.py antenna check).

Outputs: gate_area.tsv, diff_area.tsv and custom antenna-annotated LEFs.
"""
import re, sys, os
import klayout.db as db

LEF_DIR = "/OpenROAD-flow-scripts/flow/platforms/nangate45/lef"
GDS = "/OpenROAD-flow-scripts/flow/platforms/nangate45/gds/NangateOpenCellLibrary.gds"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/work/physical/antenna"
MACRO_LEF = os.path.join(LEF_DIR, "NangateOpenCellLibrary.macro.mod.lef")
TECH_LEF = os.path.join(LEF_DIR, "NangateOpenCellLibrary.tech.lef")
os.makedirs(OUT, exist_ok=True)

macros = {}
order = []
cur_macro = None
cur_pin = None
in_port = False
cur_layer = None
with open(MACRO_LEF) as f:
    lines = f.readlines()
for raw in lines:
    line = raw.strip()
    m = re.match(r"^MACRO\s+(\S+)", line)
    if m:
        cur_macro = m.group(1)
        macros[cur_macro] = {}
        order.append(cur_macro)
        continue
    if cur_macro and line == f"END {cur_macro}":
        cur_macro = None
        continue
    m = re.match(r"^PIN\s+(\S+)", line)
    if m and cur_macro:
        cur_pin = m.group(1)
        macros[cur_macro][cur_pin] = {"direction": None, "rects": [], "polygons": []}
        cur_layer = None
        in_port = False
        continue
    if cur_pin:
        m = re.match(r"^DIRECTION\s+(\S+)", line)
        if m:
            macros[cur_macro][cur_pin]["direction"] = m.group(1).rstrip(";")
        if line == "PORT":
            in_port = True
        elif line == "END" and in_port and cur_layer is None:
            in_port = False
        elif in_port:
            m = re.match(r"^LAYER\s+(\S+)\s*;", line)
            if m:
                cur_layer = m.group(1)
                continue
            m = re.match(r"^RECT\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s+([-\d.]+)\s*;", line)
            if m and cur_layer == "metal1":
                macros[cur_macro][cur_pin]["rects"].append(tuple(float(x) for x in m.groups()))
            m = re.match(r"^POLYGON\s+(.*);", line)
            if m and cur_layer == "metal1":
                vals = [float(x) for x in m.group(1).split()]
                macros[cur_macro][cur_pin]["polygons"].append(list(zip(vals[0::2], vals[1::2])))
            if line == "END" and cur_layer is not None:
                cur_layer = None
                continue
        if line == f"END {cur_pin}":
            cur_pin = None
            in_port = False
            cur_layer = None

ly = db.Layout()
ly.read(GDS)
dbu = ly.dbu


def dbu_pt(x):
    return int(round(x / dbu))


def layer_region(cell, layer, dt=0):
    idx = ly.find_layer(layer, dt)
    return db.Region(cell.shapes(idx)) if idx is not None else db.Region()


cell_names = set(c.name for c in ly.each_cell())
gate_rows = []
diff_rows = []
for macro in order:
    if macro not in cell_names:
        continue
    cell = ly.cell(macro)
    active = layer_region(cell, 1, 0)
    nwell = layer_region(cell, 3, 0)
    nplus = layer_region(cell, 4, 0)
    poly = layer_region(cell, 9, 0)
    cont = layer_region(cell, 10, 0)
    metal1 = layer_region(cell, 11, 0)
    gate = poly & active
    diode = (nplus & active) - nwell
    for pin, info in macros[macro].items():
        if not info["rects"] and not info["polygons"]:
            continue
        pr = db.Region()
        for (x1, y1, x2, y2) in info["rects"]:
            pr.insert(db.Box(dbu_pt(x1), dbu_pt(y1), dbu_pt(x2), dbu_pt(y2)))
        for pts in info["polygons"]:
            pr.insert(db.Polygon([db.Point(dbu_pt(x), dbu_pt(y)) for x, y in pts]))
        pmetal = pr & metal1
        if pmetal.is_empty():
            pmetal = metal1.interacting(pr)
        if pmetal.is_empty():
            continue
        conts = cont.interacting(pmetal)
        if conts.is_empty():
            continue
        if info["direction"] in ("INPUT", "CLOCK"):
            polys = poly.interacting(conts)
            if not polys.is_empty():
                gsel = gate.interacting(polys) & polys
                area = gsel.area() * dbu * dbu
                if area > 1e-9:
                    gate_rows.append((macro, pin, area))
        dsel = diode.interacting(conts)
        if not dsel.is_empty():
            darea = dsel.area() * dbu * dbu
            if darea > 1e-9:
                diff_rows.append((macro, pin, darea))

with open(os.path.join(OUT, "gate_area.tsv"), "w") as f:
    for macro, pin, area in gate_rows:
        f.write(f"{macro}\t{pin}\t{area:.6f}\n")
with open(os.path.join(OUT, "diff_area.tsv"), "w") as f:
    for macro, pin, area in diff_rows:
        f.write(f"{macro}\t{pin}\t{area:.6f}\n")

gate_map = {(m, p): a for m, p, a in gate_rows}
diff_map = {(m, p): a for m, p, a in diff_rows}

print(f"gate rows: {len(gate_rows)}, diff rows: {len(diff_rows)}")
for m, p in [("INV_X1", "A"), ("INV_X1", "ZN"), ("NAND2_X1", "A1"), ("BUF_X1", "A"), ("DFF_X1", "D"), ("DFF_X1", "CK"), ("ANTENNA_X1", "A")]:
    print(" ", m, p, "gate=", gate_map.get((m, p)), "diff=", diff_map.get((m, p)))

# ---- Write modified macro LEF ----
out_lines = []
cur_macro = None
cur_pin = None
for raw in lines:
    line = raw.strip()
    m = re.match(r"^MACRO\s+(\S+)", line)
    if m:
        cur_macro = m.group(1)
    m = re.match(r"^PIN\s+(\S+)", line)
    if m and cur_macro:
        cur_pin = m.group(1)
    m = re.match(r"^ANTENNADIFFAREA\s+[-\d.]+\s*;", line)
    if m and cur_macro and cur_pin:
        val = diff_map.get((cur_macro, cur_pin))
        if val is not None:
            out_lines.append(f"    ANTENNADIFFAREA {val:.6f} ;\n")
            continue
    out_lines.append(raw)
    if cur_macro and cur_pin:
        m = re.match(r"^DIRECTION\s+(INPUT|OUTPUT|INOUT|CLOCK)\s*;", line)
        if m:
            val = gate_map.get((cur_macro, cur_pin))
            if val is not None:
                out_lines.append(f"    ANTENNAGATEAREA {val:.6f} ;\n")
            dval = diff_map.get((cur_macro, cur_pin))
            if dval is not None:
                out_lines.append(f"    ANTENNADIFFAREA {dval:.6f} ;\n")
    if cur_pin and line == f"END {cur_pin}":
        cur_pin = None

with open(os.path.join(OUT, "NangateOpenCellLibrary.macro.ant.lef"), "w") as f:
    f.writelines(out_lines)

# ---- Write modified tech LEF with per-metal 300:1 antenna area rule ----
tech_out = []
layer_re = re.compile(r"^LAYER\s+(metal\d+)\s*$")
cur_layer_name = None
in_routing_metal = False
for raw in open(TECH_LEF).readlines():
    s = raw.strip()
    m = layer_re.match(s)
    if m:
        cur_layer_name = m.group(1)
        in_routing_metal = False
        tech_out.append(raw)
        continue
    if cur_layer_name and s.startswith("TYPE ROUTING"):
        in_routing_metal = True
    if cur_layer_name and s == f"END {cur_layer_name}":
        if in_routing_metal:
            tech_out.append("  ANTENNAMODEL OXIDE1 ;\n")
            tech_out.append("  ANTENNAAREARATIO 300 ;\n")
        tech_out.append(raw)
        cur_layer_name = None
        in_routing_metal = False
        continue
    tech_out.append(raw)
with open(os.path.join(OUT, "NangateOpenCellLibrary.tech.ant.lef"), "w") as f:
    f.writelines(tech_out)
print("wrote lef files to", OUT)
