# OpenIC PolarBear reproduction — entry points
# EDA commands run inside the local podman image (or with an equivalent local toolchain).
IMAGE ?= localhost/openic-digital:0.1.0
RUN   := podman run --rm --network none --security-opt label=disable -v $(CURDIR):/work -w /work $(IMAGE) bash -c

.PHONY: model test sim regression synth sta antenna-lef pnr pnr_flex report all clean

model:
	$(RUN) "python3 model/polar_model.py && python3 model/unrolled_model.py"

test:
	$(RUN) "bash tests/run_tests.sh"

sim:
	$(RUN) "iverilog -g2012 -o sim/flex.vvp rtl/flex_decoder.sv tb/tb_flex.sv && \
	  vvp sim/flex.vvp +VEC=sim/vectors/case_scl_hi.txt && \
	  iverilog -g2012 -o sim/unr.vvp rtl/unrolled_decoder.sv tb/tb_unrolled.sv && \
	  vvp sim/unr.vvp +VEC=sim/vectors/unr_overlap.txt"

regression:
	$(RUN) "bash scripts/run_regression.sh"

synth:
	$(RUN) "mkdir -p synthesis/reports && \
	  yosys -s synthesis/scripts/synth_unrolled.ys > synthesis/reports/unrolled_yosys.log 2>&1 && \
	  yosys -s synthesis/scripts/synth_flex.ys > synthesis/reports/flex_yosys.log 2>&1"

sta:
	$(RUN) "bash physical/scripts/run_sta.sh"

# Derive per-pin ANTENNAGATEAREA / ANTENNADIFFAREA and antenna-annotated LEFs from GDS.
# Outputs: physical/antenna/{gate_area.tsv,diff_area.tsv,NangateOpenCellLibrary.*.ant.lef}
antenna-lef:
	$(RUN) "mkdir -p physical/antenna && /opt/orfs-python/bin/python3 physical/scripts/gen_antenna_lef.py /work/physical/antenna"

# Physical flow: requires the pre-synthesized netlists and custom antenna LEF (make antenna-lef).
pnr:
	$(RUN) "bash physical/scripts/run_pnr_preset.sh polar_unrolled"

pnr_flex:
	$(RUN) "bash physical/scripts/run_pnr_preset.sh polar_flex"

report:
	$(RUN) "python3 scripts/check_artifacts.py"

all: model test synth sta report

clean:
	rm -rf sim/*.vvp physical/runs/* runs/* __pycache__ model/__pycache__ scripts/__pycache__
