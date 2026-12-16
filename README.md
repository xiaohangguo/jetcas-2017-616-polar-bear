# OpenIC PolarBear — 双架构极化码译码器复现（JETCAS-2017-616）

PolarBear（Giard et al., IEEE JETCAS 2017, DOI `10.1109/JETCAS.2017.2745704`）双架构译码器复现：
- **灵活核**：SC / SC-Flip (T=8) / CRC 辅助 SCL (L=4)，(1024,512)，6-bit LLR，8-bit 路径度量，CRC-8 `0x1D7`。
- **展开核**：系统码 (1024,869)，fast-SSC 全展开 K=6 分组流水（LAT=46 拍，支持 II=50），内部 5-bit LLR。

本仓库是开源学术离线复现（Nangate45/FreePDK45 45 nm 代理工艺；目标 28 nm FD-SOI 授权 PDK 不可得，不宣称同工艺签核）。

## 复现底座：OpenIC-EDA

本工作基于 OpenIC 开源数字 EDA 底座 [OpenIC-Lab/openic-eda](https://github.com/OpenIC-Lab/openic-eda) 完成（使用的版本为 `51a6f5eb`）。该底座提供统一的 Podman 数字 EDA 镜像 `localhost/openic-digital:0.1.0`（由 `digital/Dockerfile` 基于固定 ORFS base 构建，集成 OpenROAD/OpenSTA/OpenRCX、ORFS、Yosys、ABC、Icarus Verilog、Verilator、KLayout Python、Kepler Formal 等开源工具及 Nangate45 等开源学术 PDK），并附带 GCD 工具链自检示例。本仓库的模型、RTL、回归、综合、物理流程与后仿脚本均在该底座镜像内运行和验证；`Makefile` 中的 `IMAGE ?= localhost/openic-digital:0.1.0` 即指该底座镜像，可按 openic-eda 文档自行构建。

## 目录结构

```
model/                 独立 Python 黄金模型（polar_model.py / unrolled_model.py）
rtl/                   可综合 SystemVerilog（flex_decoder.sv, flex_decoder_baseline.sv, unrolled_decoder.sv）
tb/                    自检测试平台（tb_flex.sv, tb_unrolled.sv）
sim/vectors/           27 组测试向量（种子 616，模型生成）
scripts/               回归/向量生成/曲线脚本（run_regression.sh 等）
synthesis/             Yosys/ABC 脚本与 Nangate45 综合网表（flex 75 MB, unrolled 33 MB）及前仿报告
constraints/           时序约束（10 ns, 0.2 ns uncertainty, 2 ns IO delay）
physical/scripts/      ORFS/OpenROAD 物理流程、天线 LEF 生成、diode-only 修复 hook、ECO、后仿脚本
physical/lvs/          自写 FreePDK45 KLayout LVS deck 与单胞/层次化测试生成脚本
physical/antenna/      从 GDS 提取的 pin gate/diff 面积表（TSV）
results/               结果 JSON、曲线数据、回归日志、最终结果清单
figures/               FER/BER、量化、延迟曲线图
report/                面向 OpenIC 的脱敏中文报告与插图（含最终版图/架构示意图）
tests/                 模型单元测试 + 回归入口
```

## 快速开始

容器（推荐使用 OpenROAD-flow-scripts + OpenSTA/OpenRCX + Yosys/ABC + Icarus/Verilator + KLayout 的本地镜像）：

```bash
# 模型自检
make model
# 单元测试（Python unittest）+ 27 组 RTL 回归
make test
# 单示例仿真
make sim
# 逻辑综合（需要容器内 Yosys + Nangate45 liberty）
make synth
# 天线 LEF 属性生成
make antenna-lef
```

若已安装本地工具，也可直接运行：

```bash
python3 -m unittest discover -s tests -v
bash scripts/run_regression.sh
```

## 验证与结果摘要

- **RTL 回归**：27/27 PASS（14 定向 + 8 随机 + 5 展开核）；展开核 12 帧 overlap 每 50 拍注入，首帧延迟 46 拍、输出间隔 50 拍。
- **灵活核周期**：SC 1841（基线 2081）、SCF 1841×尝试（T=8 最坏 14728）、SCL 2361（基线 2601）。
- **综合（Nangate45）**：flex 571,265 cells / 976,643.206 µm² / 69,039 FF；unrolled 283,190 cells / 444,088.596 µm² / 25,668 FF。
- **最终展开核版图 `final-eco-v3`**：die 1128.42×1128.42 µm (1.273 mm²)，728,407 components，356,180 nets；1,894 个 `ANTENNA_X1` 二极管。
  - KLayout FreePDK45 全芯片 DRC：**0 违规**（FEOL/BEOL/Off-grid/ANTENNA 全开，无豁免/跳过）。
  - 布线后 STA：setup WNS 0/TNS 0，worst slack **+5.81 ns**，min period 4.19 ns（Fmax **238.80 MHz**）；max_cap/max_slew/max_fanout = **0**；vectorless 功耗估计 **42.2 mW @ 100 MHz**。
  - 残余：**hold 838 条，最差 −0.03 ns**（0.20 ns hold uncertainty 下未闭环，如实记录）。
  - Kepler Formal 门级 LEC（综合网表 vs 最终网表）：**UNSAT / IDENTICAL**。
  - Verilator 零延迟门级回归（330,312 实例）：5 组向量（含 12 帧 overlap）全 PASS。
  - SDF 由最终 ODB/SPEF 生成（`report/` 与 `physical/reports/postroute_sta_sdf.log` 摘要）；SDF 时序门级仿真未完成（Icarus vvp 初始化挂起 / Verilator 时序展开超出 15 GB 主机内存）。
  - 自写 FreePDK45 LVS deck 在 8 个标准单元 + 2-cell 层次化用例上 netlists match；全芯片 LVS 未运行。
- **flex 核**：571k cells，完成 RTL/综合/前仿，物理 PnR 未完成。
- **重要限制**：目标 ST 28 nm FD-SOI 授权 PDK 缺失；Nangate45 仅单典型角（25°C/1.1 V）；全部 PPA/DRC/LVS 为异工艺代理结果。

详细报告见 [`report/report.md`](report/report.md)，结果 JSON 见 [`results/result.json`](results/result.json)，最终版图哈希与目录见 [`results/manifest.json`](results/manifest.json)。

## 天线修复流程（L3 关键）

Nangate45 原 LEF 无天线属性、tech LEF 无 antenna 规则。流程：
1. `python3 physical/scripts/gen_antenna_lef.py physical/antenna` 从 GDS 计算每个输入 pin 的 `ANTENNAGATEAREA`（poly∩active）和 `ANTENNADIFFAREA`（nplus∩active−nwell），生成带 `ANTENNAAREARATIO 300` 的 LEF。
2. ORFS GRT/route 阶段通过 `TECH_LEF/SC_LEF` 覆盖使用该 LEF；`ant_diode_repair_grt.tcl` / `ant_diode_repair_drt.tcl` 使用 **diode-only** `repair_antennas`（不插 jumpers），`preempt_ant_patch.tcl` 做 PAR=270 预插，`eco_add_diodes.tcl` 对残余 3 条输入网做后布线 ECO。
3. 最终 KLayout FreePDK45 全芯片 DRC = 0。

## 测试

```bash
# 容器内
make test
# 或仅模型单元测试
python3 -m unittest discover -s tests -v
```

单元测试覆盖：PW 冻结集/首信息位/延迟公式、系统码编码一致性、CRC-8 校验、定点 SC 无噪声解码、展开核 fast-SSC 无噪声解码。RTL 回归由 `scripts/run_regression.sh` 编译 `flex_decoder.sv` / `unrolled_decoder.sv` 并逐向量比对。

## 开源工具与许可

- 工具：OpenROAD/OpenSTA/OpenRCX 26Q4、OpenROAD-flow-scripts、Yosys 0.68+post、ABC、Icarus Verilog 12.0、Verilator 5.032、KLayout Python、Kepler Formal（随 ORFS 镜像）。
- PDK：Nangate45 / FreePDK45 开放学术 45 nm 库（随 ORFS 提供）。
- 本仓库原创代码/模型/RTL/脚本采用 MIT License（见 `LICENSE`）；第三方工具与 Nangate45/FreePDK45 库遵循各自许可。仓库不包含论文 PDF、受限 PDK、原始 GDS/ODB/SPEF 大文件或凭据。

## 复现命令（物理）

```bash
# 在 ORFS+OpenROAD 容器内（需要预置综合网表与 ORFS 流程）
bash physical/scripts/run_pnr_preset.sh polar_unrolled   # 基础 PnR
bash physical/scripts/run_pnr_ant3.sh                    # 天线修复重跑（GRT/route/finish）
bash physical/scripts/run_finish_after_eco.sh             # ECO 后 fill/final
# 后仿/STA/SDF：OpenROAD 执行 physical/scripts/postroute_sta_sdf.tcl
# LVS：python3 physical/lvs/FreePDK45_lvs.py + KLayout 包装器
```
