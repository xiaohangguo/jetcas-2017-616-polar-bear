"""FreePDK45 / Nangate45 LVS deck for ORFS klayout_lvs.py wrapper.

Transistor-level extraction from GDS:
  layers: active=1/0, pwell=2/0, nwell=3/0, nplus=4/0, pplus=5/0,
          poly=9/0, cont=10/0, metal1..metal10=11,13,...,29 (via_k=12,14,...,28)
  devices: NMOS_VTL (active in pwell under poly), PMOS_VTL (active in nwell under poly)
  connectivity: SD/poly/tap -- cont -- metal1 -- via1 -- metal2 ... metal10
  bulk: pwell -> VSS, nwell -> VDD (global substrate/well ties)
  context-aware device names match Nangate CDL (.SUBCKT in NangateOpenCellLibrary.cdl)
"""

from klayout_lvs import mos4

THREADS = 2


def lvs(deck):
    active = deck.polygons(1, 0)
    pwell = deck.polygons(2, 0)
    nwell = deck.polygons(3, 0)
    nplus = deck.polygons(4, 0)
    pplus = deck.polygons(5, 0)
    poly = deck.polygons(9, 0)
    cont = deck.polygons(10, 0)
    metals = [deck.polygons(11, 0)]
    vias = []
    metal_texts = [deck.labels(11, 0)]
    for k in range(1, 10):
        vias.append(deck.polygons(12 + 2 * (k - 1), 0))
        m = 13 + 2 * (k - 1)
        metals.append(deck.polygons(m, 0))
        metal_texts.append(deck.labels(m, 0))

    gate = poly & active
    nact = active & pwell
    pact = active & nwell
    ngate = gate & pwell
    pgate = gate & nwell
    nsd = nact - ngate
    psd = pact - pgate
    ptap = active & pwell & pplus
    ntap = active & nwell & nplus

    deck.extract_devices(
        mos4("NMOS_VTL"),
        {"SD": nsd, "G": ngate, "tS": nsd, "tD": nsd, "tG": poly, "tB": pwell, "W": pwell},
    )
    deck.extract_devices(
        mos4("PMOS_VTL"),
        {"SD": psd, "G": pgate, "tS": psd, "tD": psd, "tG": poly, "tB": nwell, "W": nwell},
    )

    # connectivity
    deck.connect(pwell, ptap)
    deck.connect(nwell, ntap)
    for layer in (nsd, psd, ptap, ntap, poly):
        deck.connect(layer, cont)
    deck.connect(cont, metals[0])
    for k in range(9):
        deck.connect(metals[k], vias[k])
        deck.connect(vias[k], metals[k + 1])

    # labels (pin texts)
    for m, t in zip(metals, metal_texts):
        deck.connect(m, t)

    # global wells (joined to supply pins after extraction)
    deck.connect_global(pwell, "VPW")
    deck.connect_global(nwell, "VNW")

    # force extraction, then tie well/body nets to VSS/VDD supply pins
    netlist = deck.netlist()
    for c in netlist.each_circuit():
        names = {}
        for n in c.each_net():
            if n.name:
                for comp in n.name.split(","):
                    names.setdefault(comp, n)
        for well, supply in (("VPW", "VSS"), ("VNW", "VDD")):
            if well in names and supply in names and names[well] is not names[supply]:
                c.join_nets(names[supply], names[well])

    deck.align()
    netlist.simplify()
    deck.schematic.simplify()

    for dev in ("NMOS_VTL", "PMOS_VTL"):
        for par in ("W", "L"):
            deck.tolerance(dev, par, absolute=0.001, relative=0.001)

    return deck.compare()
