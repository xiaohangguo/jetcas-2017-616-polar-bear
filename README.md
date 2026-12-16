# OpenIC PolarBear — 双架构极化码译码器复现（JETCAS-2017-616）

[![DRC](https://img.shields.io/badge/KLayout%20DRC-0%20violations-brightgreen)](#最终版图验收摘要)
[![LEC](https://img.shields.io/badge/Kepler%20LEC-UNSAT%20%2F%20IDENTICAL-blue)](#最终版图验收摘要)
[![Tests](https://img.shields.io/badge/model%20unit%20tests-5%20passed-brightgreen)](#测试)

复现论文 **PolarBear: A 28-nm FD-SOI ASIC for Decoding of Polar Codes**（Giard et al., IEEE JETCAS 2017, DOI [`10.1109/JETCAS.2017.2745704`](https://doi.org/10.1109/JETCAS.2017.2745704)）的双架构极化码译码器：

- **灵活核**：SC / SC-Flip（T=8）/ CRC 辅助 SCL（L=4），(1024,512)，6-bit 信道/内部 LLR，8-bit 路径度量，CRC-8 `0x1D7`。
- **展开核**：系统码 (1024,869)，fast-SSC 全展开 K=6 分组流水（LAT=46 拍，支持 II=50），内部 5-bit LLR、信道 4-bit LLR。

> 工艺说明：论文对应的授权 28 nm FD-SOI PDK 不可得。本仓库所有物理/PPA 结果均为 **Nangate45 / FreePDK45 45 nm 开源学术 PDK**（单典型角 25°C / 1.1 V）上的异工艺代理结果，不宣称同工艺 PPA、温度稳定性或代工厂签核。

完整脱敏复现报告见 [`report/report.md`](report/report.md)（含架构、建模约定、开源 EDA/PDK 信息、验证方法、结果与限制及全部插图）。

## 复现底座：OpenIC-EDA

本工作基于 OpenIC 开源数字 EDA 底座 [OpenIC-Lab/openic-eda](https://github.com/OpenIC-Lab/openic-eda)（使用版本 `51a6f5eb`）完成。该底座提供统一的 Podman 数字 EDA 镜像 `localhost/openic-digital:0.1.0`（由 `digital/Dockerfile` 基于固定 ORFS base 构建，集成 OpenROAD/OpenSTA/OpenRCX、ORFS、Yosys、ABC、Icarus Verilog、Verilator、KLayout Python、Kepler Formal 等开源工具及 Nangate45 等开源学术 PDK），并附带 GCD 工具链自检示例。本仓库的模型、RTL、回归、综合、物理流程与后仿脚本均在该底座镜像内运行和验证；`Makefile` 中的 `IMAGE ?= localhost/openic-digital:0.1.0` 即指该底座镜像。

开源工具链：OpenROAD/OpenSTA/OpenRCX `26Q4-3723-ge545fa7c8a`、[OpenROAD-flow-scripts](https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts)、[Yosys](https://github.com/YosysHQ/yosys) `0.68+post`、[ABC](https://github.com/berkeley-abc/abc)、[Icarus Verilog](https://github.com/steveicarus/iverilog) `12.0`、[Verilator](https://github.com/verilator/verilator) `5.032`、[KLayout](https://www.klayout.de/) Python、Kepler Formal（随 ORFS 工具链）；PDK：[Nangate45 / FreePDK45](https://www.eda.ncsu.edu/wiki/FreePDK45:Contents) 开源学术库。

## 架构设计

### 灵活核（`rtl/flex_decoder.sv`）

半并行 SC 架构，P=64 lane，Lmax=4 个 decoder core 与 4 组 LLR/部分和/路径存储 bank。每 path 含 37 行 × 64 lane × 6-bit LLR 存储（等效 56,832 FF）、1344-bit 左部分和缓存、1024-bit `u` 向量、8-bit CRC/路径度量。SCL FORK 单拍完成 8 候选排序（2L→L）、4 路径跨 bank 状态复制、metric/CRC 更新；SCF 使用 7 项插入排序器，最多 8 次单比特翻转尝试。含冻结前缀跳过优化，周期降低约 11.5%（基线保留在 `rtl/flex_decoder_baseline.sv`）。

![灵活核架构与验证结果](./report/assets/arch_flex.png)

### 展开核（`rtl/unrolled_decoder.sv`，由 `scripts/gen_unrolled_rtl.py` 生成）

PW 冻结集 fast-SSC DAG（b=55, FC=29）：289 个 op，含 72 个 F/G/Combine 节点、37 Rate-1、15 SPC4、12 Rep4/8、9 Rate-0。5 位饱和定点算术；按依赖深度分 K=6 组，135 个跨组寄存器（20,960 bit），实现延迟 **46 拍**、II≥46（按 50 拍测试）。这是分组全展开流水，不是论文 283 拍部分流水。

![展开核架构与最终物理/DRC 结果](./report/assets/arch_unrolled.png)

### 建模与约定（`model/polar_model.py`、`model/unrolled_model.py`）

- 冻结集：PW 构造 β=2^(1/4)；(1024,512) b=127/FC=52；+CRC8（520 信息位）b=127/FC=50；(1024,869) b=55/FC=29。论文码本未公开；PW b=127 与论文 SC 延迟公式 1833 拍精确吻合。
- 编码：非系统码 `x = u F^⊗n`；系统码用 Sarkis 递归算法（核对 `c_A = payload`、冻结位为 0）。BPSK：0→+1、1→−1；LLR=2y/σ²。
- CRC-8：poly `0x1D7`（移位 `0xD7`），init=0，refin/refout=false，xorout=0；CRC 位附在载荷后（MSB 先）。
- 量化：对称补码限幅 ±(2^(w−1)−1)；信道 LLR=clip(round(LLR/δ))；F/G min-sum 饱和。灵活核 Qi=6、Qc=6、PM=8；展开核 Qi=5、Qc=4；基线 δ=1.0。
- SCL：8 位饱和路径度量，候选按 (PM, c=2·slot+b) 排序取前 L；CRC 通过路径中最小 PM（并列取较小 slot）；全失败回退 `crc_ok=0`。SCF：T=8，记录 7 个最小 |叶 LLR| 信息位，逐次单比特翻转。
- 测试向量由模型以固定种子 616 生成，与 RTL 逐比特一致。

## 复现结果表（论文指标对照）

| 指标（spec） | 工况 | 论文指标 | 本工作结果 | 是否达标 | 依据/说明 |
|---|---|---:|---|---|---|
| SC 延迟 | (1024,512), SC | 1833 cycles | **1841 cycles**（优化；基线 2081） | 接近未达（+0.4%） | 定点 RTL 仿真，含冻结前缀跳过 |
| SC 编码吞吐 | 336 MHz | 187.6 Mb/s | **186.9 Mb/s**（1024×336MHz/1841） | 接近未达（−0.4%） | 公式换算，非 28nm 实测 |
| SC 能耗 | 0.9 V, 336 MHz | 95 pJ/bit | 目标工艺受阻 | 未达标/受阻 | 同工艺功耗不可得，异工艺估计不可比 |
| SCF 最坏延迟 | T=8 | 14664 cycles | **14728 cycles**（1841×8） | 接近未达（+0.4%） | 定点 RTL 仿真 |
| SCF 最坏吞吐 | T=8 最坏 | 23.5 Mb/s | **23.36 Mb/s**（1024×336MHz/14728） | 接近未达（−0.6%） | 公式换算 |
| SCL 延迟 | L=4 | 2408 cycles | **2361 cycles**（优化；基线 2601） | 达标/更优（−1.9%） | 定点 RTL 仿真 |
| SCL 编码吞吐 | 308 MHz | 130.9 Mb/s | **133.6 Mb/s**（1024×308MHz/2361） | 达标/更优（+2.1%） | 公式换算 |
| SCL 能耗 | L=4 | 178.1 pJ/bit | 目标工艺受阻 | 未达标/受阻 | 无多 corner 功耗签核，异工艺不可比 |
| 展开核延迟 | (1024,869) 系统码, II=50 | 283 cycles | **46 cycles**（K=6 分组全展开流水） | 架构不同，不可直接比较 | 非论文 283 拍部分流水 |
| 展开核吞吐 | 451 MHz, II=50 | 9233.8 Mb/s | 结构支持 II=50；Nangate45 Fmax **238.80 MHz**；100MHz 仿真 2.05 Gb/s，理论 ~4.9 Gb/s | 未达标 | 451 MHz / 目标工艺不可达 |
| 展开核功耗 | 0.9 V | 10.6 mW | **42.2 mW @100 MHz**（Nangate45 最终版图矢量无关估计） | 不可比/未达标 | 异工艺默认活动率，含时钟树 13.8 mW |
| 展开核能耗 | 0.9 V | 1.15 pJ/bit | **~20.6 pJ/bit**（42.2mW / 2.048Gb/s 估算） | 不可比/未达标 | 异工艺与矢量无关估计 |

### RTL 与综合结果

- 27/27 自检回归向量 PASS（14 定向 + 8 随机 + 5 展开核，种子 616）；灵活核 22/22，展开核 5/5。
- 展开核 12 帧 overlap：每 50 拍注入一帧，首帧延迟 **46 拍**，输出间隔恒 **50 拍**。
- 综合（Nangate45，Yosys+ABC fast map）：灵活核 571,265 cells / 976,643.206 µm² / 69,039 FF；展开核 283,190 cells / 444,088.596 µm² / 25,668 FF。
- 约束：10 ns 时钟、0.20 ns uncertainty、2 ns I/O delay、0.01 pF 负载。

## 最终版图验收摘要（展开核，Nangate45，final-eco-v3）

最终版图：die 1128.42×1128.42 µm（1.273 mm²），设计面积 489,833 µm²（39% 利用率），728,407 components，356,180 nets，**1,894 个 `ANTENNA_X1` 天线二极管**；6_final.gds sha256 `8c2798f7…`、6_final.def `edf57fbb…`、6_final.v/lec `2d80425b…`、6_final.spef `c1e2a87c…`。

| 检查项 | 结果 | 状态 |
|---|---|---|
| KLayout FreePDK45 全芯片 DRC（全类别、无豁免/跳过） | **0 违规**；报告 items=0（3,324.7 s，峰值 12.3 GB） | **通过（代理工艺）** |
| OpenROAD 详细布线 DRC | 0 违规 | 通过 |
| setup 时序 @10 ns（布线后提取） | WNS 0/TNS 0；worst slack **+5.81 ns**；min period **4.19 ns**（Fmax **238.80 MHz**） | 通过 |
| max cap / slew / fanout | 0 / 0 / 0 | 通过 |
| hold 时序 | **838 条违例，最差 −0.03 ns**（0.20 ns uncertainty） | **未闭环（如实记录）** |
| 天线二极管 | 1,894 个 `ANTENNA_X1`；所有天线规则清零 | 通过 |
| 门级 LEC（Kepler Formal） | **UNSAT / IDENTICAL**（门级，非晶体管 LVS） | 通过 |
| 零延迟门级回归（Verilator） | 330,312 实例；5 组向量含 12 帧 overlap PASS | 通过 |
| SDF 生成 | OpenSTA `write_sdf` 从最终 ODB/SPEF 输出 186 MB | 通过 |
| SDF 时序门级仿真 | 未完成（Icarus vvp 初始化挂起 / Verilator 时序展开超 15 GB 内存） | **未完成/未宣称** |
| 全芯片晶体管级 LVS | 自写 deck 通过 8 标准单元 + 2-cell 层次化验证；全芯片未运行 | **未宣称** |
| 灵活核 PnR（571k cells） | 未执行 | **未完成** |
| 目标 28 nm FD-SOI 同工艺签核 | 授权 PDK 缺失 | **受阻** |

### 版图与结果图

![最终版图总览 — final-eco-v3](./report/assets/layout_final_all.png)

![详细布线视图 — final-eco-v3](./report/assets/layout_routing.png)

![灵活核 FER/BER 曲线（定点 vs 浮点）](./report/assets/fig_fer_ber_flex.png)

![展开核 FER 曲线与量化步长扫描](./report/assets/fig_unrolled_curves.png)

![量化误差](./report/assets/fig_quant_error.png)

![最差保持时间路径视图](./report/assets/timing_worst_path.png)

更多插图（时钟树版图、延迟曲线、SCF 尝试分布）及完整论述见 [`report/report.md`](report/report.md)。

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
report/                面向 OpenIC 的脱敏中文报告与插图
tests/                 模型单元测试 + 回归入口
```

## 快速开始

```bash
# 模型自检
make model
# 单元测试（5 项 Python unittest）+ 27 组 RTL 回归
make test
# 单示例仿真
make sim
# 逻辑综合（容器内 Yosys + Nangate45 liberty）
make synth
# 天线 LEF 属性生成
make antenna-lef
```

若本地已有工具，可直接运行：

```bash
python3 -m unittest discover -s tests -v   # 5 tests OK
bash scripts/run_regression.sh             # 27/27 PASS
```

## 测试

- `tests/test_model.py`：PW 冻结集/首信息位/延迟公式、系统码编码一致性、CRC-8 校验、定点 SC 无噪声解码、展开核 fast-SSC 无噪声解码（5/5 OK）。
- `scripts/run_regression.sh`：编译 `flex_decoder.sv` / `unrolled_decoder.sv`，逐向量比对 27 组向量（全 PASS）。

## 天线修复流程（L3 关键）

Nangate45 原 LEF 无天线属性、tech LEF 无 antenna 规则；OpenROAD 自动 jumpers 不满足 KLayout deck 整网连通语义。流程：
1. `python3 physical/scripts/gen_antenna_lef.py physical/antenna` 从 GDS 计算每个输入 pin 的 `ANTENNAGATEAREA`（poly∩active）和 `ANTENNADIFFAREA`（nplus∩active−nwell），生成带 `ANTENNAAREARATIO 300` 的 LEF。
2. ORFS GRT/route 阶段通过 `TECH_LEF/SC_LEF` 覆盖使用该 LEF；`ant_diode_repair_grt.tcl` / `ant_diode_repair_drt.tcl` 使用 **diode-only** `repair_antennas`（不插 jumpers），`preempt_ant_patch.tcl` 做 PAR=270 预插，`eco_add_diodes.tcl` 对残余 3 条输入网做后布线 ECO。
3. 最终 KLayout FreePDK45 全芯片 DRC = 0（1,894 个天线二极管）。

## 物理复现命令

```bash
# 在 ORFS+OpenROAD 容器内（需要预置综合网表与 ORFS 流程）
bash physical/scripts/run_pnr_preset.sh polar_unrolled   # 基础 PnR
bash physical/scripts/run_pnr_ant3.sh                    # 天线修复重跑（GRT/route/finish）
bash physical/scripts/run_finish_after_eco.sh             # ECO 后 fill/final
# 后仿/STA/SDF：OpenROAD 执行 physical/scripts/postroute_sta_sdf.tcl
# LVS：python3 physical/lvs/FreePDK45_lvs.py + KLayout 包装器
```

## 许可与数据说明

- 本仓库原创代码/模型/RTL/脚本采用 **MIT License**（见 `LICENSE`）；第三方 EDA 工具与 Nangate45/FreePDK45 库遵循各自许可。
- 仓库不包含论文 PDF、授权 PDK、原始 GDS/ODB/SPEF 大数据库或凭据；综合网表仅用于学术复现。
