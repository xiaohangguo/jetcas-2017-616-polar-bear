#!/usr/bin/env python3
import os, json, sys
req = ['rtl/flex_decoder.sv','rtl/unrolled_decoder.sv','model/polar_model.py',
       'model/unrolled_model.py','tb/tb_flex.sv','tb/tb_unrolled.sv',
       'synthesis/netlist/flex_decoder_synth.v','synthesis/netlist/unrolled_decoder_synth.v',
       'results/manifest.json','results/result.json','REPORT.md','PROGRESS.md']
missing=[p for p in req if not os.path.exists(p)]
for j in ['results/manifest.json','results/result.json']:
    if os.path.exists(j):
        d=json.load(open(j,encoding='utf-8'))
        assert d.get('challenge_id')=='JETCAS-2017-616'
print('artifacts_checked missing=%d' % len(missing), missing)
sys.exit(1 if missing else 0)
