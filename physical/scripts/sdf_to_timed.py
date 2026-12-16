#!/usr/bin/env python3
"""Convert a structural gate-level Verilog netlist plus Yosys Liberty cell models
+ OpenSTA SDF into a behavioral timed gate-level netlist for Icarus Verilog.

Method:
 - Each standard cell is expanded to its Boolean function from cells.v
   (yosys read_liberty -ignore_miss_func; write_verilog -noattr).
 - Per-instance IOPATH delays from the SDF are applied as an inertial
   assign delay on each cell output (rise, fall in picoseconds). When an
   output has multiple IOPATH arcs, the maximum per edge is used (conservative
   bound for verification at a fixed clock period).
 - Per-pin INTERCONNECT delays are applied as wire delays to the receiving
   cell pin / top-level output port.
 - DFF/DFFR cells become posedge-CK registers (async active-low reset when
   RN is present; DFFR_X1 RN is active-low per cells.v).
 - Timing checks (SETUP/HOLD/WIDTH) are not modeled; period compliance is
   evidenced separately by post-route STA.
NOTE: delays are rounded to 1 ps (timescale 1ps/1ps).
"""
import re, sys, argparse

ap = argparse.ArgumentParser()
ap.add_argument("--netlist", required=True)
ap.add_argument("--cells", required=True)
ap.add_argument("--sdf", required=True)
ap.add_argument("--output", required=True)
args = ap.parse_args()

# ---- parse cell models ----
cells_txt = open(args.cells).read()
cells = {}
for m, hdr, body in re.findall(r"module\s+(\w+)\s*\(([^)]*)\)\s*;(.*?)endmodule", cells_txt, re.S):
    ins = re.findall(r"\binput\s+(\w+)\s*;", body)
    outs = re.findall(r"\boutput\s+(\w+)\s*;", body)
    assigns = {}
    for lhs, rhs in re.findall(r"\bassign\s+(\w+)\s*=\s*(.*?)\s*;", body, re.S):
        assigns[lhs] = rhs.strip()
    cells[m] = {"inputs": ins, "outputs": outs, "assigns": assigns, "body": body}

SKIP_MASTERS = ("ANTENNA_X1", "FILLCELL_", "TAPCELL_")

# ---- parse SDF delays ----
ic = {}      # dst "inst/pin" or top port -> (rise_ps, fall_ps)
arcs = {}    # inst -> output pin -> (rise_ps, fall_ps)
timescale_ps = 1000.0
cur_inst = None
n_ic = n_arc = 0
pair_re = re.compile(r"\(\s*([-+0-9.eE]+)::([-+0-9.eE]+)\s*\)")
inst_re = re.compile(r"^\s*\(INSTANCE\s+([^)]*)\)")
with open(args.sdf, "r", errors="ignore") as f:
    for line in f:
        if "TIMESCALE" in line:
            mm = re.search(r"TIMESCALE\s+(\d+)\s*(fs|ps|ns|us)", line)
            if mm:
                timescale_ps = float(mm.group(1)) * {"fs": 1e-3, "ps": 1.0, "ns": 1e3, "us": 1e6}[mm.group(2)]
            continue
        m = inst_re.match(line)
        if m:
            name = m.group(1).strip()
            cur_inst = name if name else None
            continue
        if "(INTERCONNECT " in line:
            toks = line.replace("(", " ").replace(")", " ").split()
            if len(toks) < 3:
                continue
            src, dst = toks[1], toks[2]
            pairs = pair_re.findall(line)
            if not pairs:
                continue
            vals = [max(abs(float(a)), abs(float(b))) * timescale_ps for a, b in pairs]
            r = vals[0]
            fl = vals[1] if len(vals) > 1 else vals[0]
            ic[dst] = (int(round(r)), int(round(fl)))
            n_ic += 1
            continue
        if "(IOPATH " in line and cur_inst:
            toks = line.replace("(", " ").replace(")", " ").split()
            if len(toks) < 3:
                continue
            src, dst = toks[1], toks[2]
            pairs = pair_re.findall(line)
            if not pairs:
                continue
            vals = [max(abs(float(a)), abs(float(b))) * timescale_ps for a, b in pairs]
            r = vals[0]
            fl = vals[1] if len(vals) > 1 else vals[0]
            r, fl = int(round(r)), int(round(fl))
            d = arcs.setdefault(cur_inst, {})
            old = d.get(dst, (0, 0))
            d[dst] = (max(old[0], r), max(old[1], fl))
            n_arc += 1
            continue
print(f"parsed SDF: ic={n_ic} iopath={n_arc} insts_with_arcs={len(arcs)}")

# ---- parse netlist ----
v = open(args.netlist).read()
inst_pat = re.compile(r"^ (\w+_X\d+) (\w+) \((.*?)\);\s*$", re.M | re.S)
first = None
for m in inst_pat.finditer(v):
    first = m
    break
if first is None:
    sys.exit("no instances found in netlist")
header = v[:first.start()]
header = header.replace("`timescale", "// timescale").strip()
out = []
out.append("`timescale 1ps/1ps\n" + header + "\n")
wcnt = 0
regcnt = 0
skipped = 0
inst_count = 0


def expand(expr, pins, assigns, depth=0):
    if depth > 50:
        return expr

    def repl(tok):
        w = tok.group(0)
        if w in pins:
            return pins[w]
        if w in assigns:
            return "(" + expand(assigns[w], pins, assigns, depth + 1) + ")"
        return w
    return re.sub(r"\b[A-Za-z_]\w*\b", repl, expr)


def emit(s):
    out.append(s + "\n")


for m in inst_pat.finditer(v):
    master, inst, body = m.group(1), m.group(2), m.group(3)
    inst_count += 1
    if any(master.startswith(p) for p in SKIP_MASTERS) or master not in cells:
        if master not in cells and not any(master.startswith(p) for p in SKIP_MASTERS):
            print("WARNING: skipping master without model:", master, inst)
        skipped += 1
        continue
    pins = {}
    for p, y in re.findall(r"\.(\w+)\(([^)]*)\)", body, re.S):
        y = y.strip()
        if y:
            pins[p] = y
    model = cells[master]
    ins, outs, assigns = model["inputs"], model["outputs"], model["assigns"]
    for p in ins:
        if p in pins:
            d = ic.pop(f"{inst}/{p}", (0, 0))
            if max(d) > 0:
                wcnt += 1
                wn = f"__dw{wcnt}"
                emit(f"wire #({d[0]},{d[1]}) {wn} = {pins[p]};")
                pins[p] = wn
    if master.startswith("DFF"):
        dly = arcs.pop(inst, {})
        ck = pins.get("CK")
        d = pins.get("D")
        rn = pins.get("RN")
        sn = pins.get("SN")
        if ck is None or d is None:
            print("WARNING: DFF missing CK/D:", inst, master)
            skipped += 1
            continue
        regcnt += 1
        rn_name = f"__r{regcnt}"
        emit(f"reg {rn_name};")
        if rn is not None and sn is not None:
            emit(f"always @(posedge {ck} or negedge {rn} or negedge {sn}) if (!{rn}) {rn_name} <= 1'b0; else if (!{sn}) {rn_name} <= 1'b1; else {rn_name} <= {d};")
        elif rn is not None:
            emit(f"always @(posedge {ck} or negedge {rn}) if (!{rn}) {rn_name} <= 1'b0; else {rn_name} <= {d};")
        elif sn is not None:
            emit(f"always @(posedge {ck} or negedge {sn}) if (!{sn}) {rn_name} <= 1'b1; else {rn_name} <= {d};")
        else:
            emit(f"always @(posedge {ck}) {rn_name} <= {d};")
        for outp in ("Q", "QN"):
            if outp in pins and pins[outp]:
                y = pins[outp]
                dr, df = dly.get(outp, (0, 0))
                ir, ifl = ic.pop(y, (0, 0))
                tr, tf = dr + ir, df + ifl
                val = f"~{rn_name}" if outp == "QN" else rn_name
                if max(tr, tf) > 0:
                    emit(f"assign #({tr},{tf}) {y} = {val};")
                else:
                    emit(f"assign {y} = {val};")
        continue
    dly = arcs.pop(inst, {})
    for outp in outs:
        if outp not in pins or not pins[outp]:
            continue
        if outp not in assigns:
            print("WARNING: no assign for output", master, outp)
            continue
        val = expand(assigns[outp], pins, assigns)
        dr, df = dly.get(outp, (0, 0))
        y = pins[outp]
        ir, ifl = ic.pop(y, (0, 0))
        tr, tf = dr + ir, df + ifl
        if max(tr, tf) > 0:
            emit(f"assign #({tr},{tf}) {y} = {val};")
        else:
            emit(f"assign {y} = {val};")

emit("endmodule")
open(args.output, "w").write("".join(out))
print(f"instances={inst_count} skipped={skipped} regs={regcnt} delay_wires={wcnt}")
print(f"leftover ic={len(ic)} leftover arcs={len(arcs)}")
if ic:
    print("sample leftover ic:", list(ic.items())[:5])
if arcs:
    print("sample leftover arcs:", list(arcs.items())[:3])
