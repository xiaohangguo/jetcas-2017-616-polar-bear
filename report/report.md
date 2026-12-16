
挑战：`JETCAS-2017-616`（`0.2-draft`）· 报告版本：最终版图 `final-eco-v3`（2026-12-16）· 状态：L3 证据包基于开源学术 45 nm 代理工艺（Nangate45）完成；目标 28 nm FD-SOI 授权 PDK 缺失，同工艺 PPA/DRC/LVS/温度稳定性受阻。

## 范围（Scope）

**论文参考.** *PolarBear: A 28-nm FD-SOI ASIC for Decoding of Polar Codes*，Giard、Balatsoukas-Stimming、Müller、Bonetti、Thibeault、Gross、Flatresse、Burg，IEEE JETCAS 2017，DOI `10.1109/JETCAS.2017.2745704`（使用 arXiv v2 12 页版本；正式 IEEE 14 页版本未取得，已记录版本差异）。

**复现目标.**
1. 灵活核：固定 (1024,512)，信道/内部 LLR 6 位，SCL 路径度量 8 位，L=4，CRC-8 `x^8+x^7+x^4+x^2+x+1`（`0x1D7`），支持 SC / SC-Flip（T=8）/ CRC 辅助 SCL，可配置 `frozen_mask`。
2. 专用展开核：系统码 (1024,869)，信道 4 位 LLR，内部 5 位 LLR，fast-SSC 全展开结构，目标启动间隔 II=50 拍。
3. 功能验证：`known`、`retry`、`paths`、`overlap` 测试，以及综合面积/时序和物理实现证据。

**架构设计披露.**
- **灵活核（`rtl/flex_decoder.sv`）**：半并行 SC 架构，P=64 lane，Lmax=4 个 decoder core 与 4 组 LLR/部分和/路径存储 bank。每 path 含 37 行 × 64 lane × 6-bit LLR 存储（等效 56,832 FF）、1344-bit 左部分和缓存、1024-bit `u` 向量、8-bit CRC/路径度量。SCL FORK 单拍完成 8 候选排序（2L→L）、4 路径跨 bank 状态复制、metric/CRC 更新；SCF 使用 7 项插入排序器，最多 8 次单比特翻转尝试。含冻结前缀跳过优化（跳过首信息位之前冻结前缀，周期下降约 11.5%，基线版本保留）。接口：`clk, rst_n, mode, frozen_mask, llr_valid, llr_in[5:0], frame_ready, bits_out[1023:0], out_valid, crc_ok, attempts_used[3:0]`。
- **展开核（`rtl/unrolled_decoder.sv`，由 `scripts/gen_unrolled_rtl.py` 生成）**：PW 冻结集 fast-SSC DAG（b=55, FC=29）：共 289 个 op，含 72 个 F/G/Combine 节点、37 Rate-1、15 SPC4、12 Rep4/8、9 Rate-0。5 位饱和定点算术；按依赖深度分 K=6 组，135 个跨组寄存器（20,960 bit），实现延迟 **46 拍**、II≥46（按 50 拍测试）。这是分组全展开流水，**不是**论文的 283 拍部分流水；系统输出视图为 PW (1024,869) 信息位对应的 `payload_out[868:0]`。

![灵活核架构与验证结果示意](./assets/arch_flex.png)

![展开核架构与最终物理/DRC 结果示意](./assets/arch_unrolled.png)

**建模与约定披露（`model/polar_model.py`、`model/unrolled_model.py`）.**
- 冻结集：PW 构造 β=2^(1/4)；(1024,512) b=127/FC=52；+CRC8（520 信息位）b=127/FC=50；(1024,869) b=55/FC=29。论文冻结码本未公开，使用 PW 构造（其延迟公式 1833 拍与 b=127 精确吻合）。
- 编码：非系统码 `x = u F^⊗n`；系统码用 Sarkis 递归算法（核对 `c_A = payload`、冻结位为 0）。BPSK：0→+1、1→−1；LLR = 2y/σ²。
- CRC-8：多项式 0x1D7（移位用 0xD7），init=0，refin/refout=false，xorout=0；CRC 位附加在载荷后（MSB 先），解码末在信息位索引升序后 8 位校验为 0。
- 量化：对称补码限幅 ±(2^(w−1)−1)；信道 LLR=clip(round(LLR/δ))；内部 F/G min-sum 饱和。灵活核 Qi=6、Qc=6、PM=8；展开核 Qi=5、Qc=4；基线 δ=1.0（扫描 0.75–1.5）。
- SCL：8 位饱和路径度量，候选按 (PM, c=2·slot+b) 排序取前 L；在通过 CRC 的路径中选最小 PM（并列取较小 slot）；无候选通过时回退最小 PM 并置 `crc_ok=0`。SCF：T=8，记录 7 个最小 |叶 LLR| 信息位（并列按解码顺序），逐次单比特翻转。
- 全部测试向量由模型以固定种子 616 生成，与 RTL 逐比特一致。

**开源 EDA 软件、PDK 与软件信息披露.**

| 组件 | 版本 / 用途 | 链接 |
|---|---|---|
| OpenROAD / OpenSTA / OpenRCX | 26Q4-3723-ge545fa7c8a：STA、寄生提取、PnR、修复、SDF | https://github.com/The-OpenROAD-Project/OpenROAD |
| OpenROAD-flow-scripts（ORFS） | 流程编排 + Nangate45 平台 | https://github.com/The-OpenROAD-Project/OpenROAD-flow-scripts |
| Yosys | 0.68+post：综合及 Liberty→Verilog 单元模型 | https://github.com/YosysHQ/yosys |
| ABC（yosys-abc） | fast 工艺映射 | https://github.com/berkeley-abc/abc |
| Icarus Verilog | 12.0：RTL 回归仿真 | https://github.com/steveicarus/iverilog |
| Verilator | 5.032：零延迟门级仿真 | https://github.com/verilator/verilator |
| KLayout | Python 模块 + FreePDK45 DRC deck（`FreePDK45_drc.py`） | https://www.klayout.de/ |
| Kepler Formal | 随 ORFS 工具链打包的等价性检查 | （随 ORFS 镜像提供） |
| Python / NumPy / Matplotlib | 黄金模型、曲线与图表生成 | https://www.python.org/ |
| Nangate45 / FreePDK45 | 开源学术 45 nm PDK 与标准单元库；仅典型角 25°C / 1.1 V | https://www.eda.ncsu.edu/wiki/FreePDK45:Contents |

论文对应的授权 28 nm FD-SOI PDK 不可用，工具链中也不存在开源 28 nm PDK。因此以下所有物理与 PPA 结果均为 **Nangate45（45 nm 学术代理工艺）** 单典型角结果，不宣称同工艺 PPA、温度稳定性或代工厂签核。

## 验证（Verification）

**RTL 与模型验证.** 27 组自检回归向量（14 定向 + 8 随机 + 5 展开核，种子 616）全部通过（`results/logs/regression.log`）：灵活核 22/22，展开核 5/5；12 帧 overlap 每 50 拍注入一帧，输出顺序正确，首帧延迟 46 拍、相邻输出间隔 50 拍。灵活核周期（最后输入拍到 `out_valid`，含 1 拍检查态）：SC 1841（基线 2081）、SCF 每次尝试 1841（T=8 最坏 14,728）、SCL 2361（基线 2601）。

**逻辑综合（Nangate45，Yosys `synth -noabc` + `dfflibmap` + ABC fast map）**
- 灵活核：571,265 cells，面积 976,643.206 µm²（0.977 mm²），69,039 FF，时序面积 321,933.948 µm²（32.96%）。
- 展开核：283,190 cells，面积 444,088.596 µm²（0.444 mm²），25,668 FF，时序面积 119,346.486 µm²（26.87%）。
- 约束 `constraints/unrolled.sdc`：10 ns 时钟、0.20 ns 时钟不确定度（同时作用于 setup/hold）、2 ns I/O 延迟、0.01 pF 输出负载。综合网表前仿 STA 因未缓冲高扇出网为负裕量，物理阶段由 buffer/repair 修复。

**物理实现（展开核，ORFS/OpenROAD，Nangate45，最终版图 final-eco-v3）**
- 流程：synth_odb → floorplan/PDN → place（利用率目标 35%，resizer `CAP_MARGIN=40`）→ CTS → global route（`CAP_MARGIN=40`、`HOLD_SLACK_MARGIN=0`）→ detailed route（布线 DRC 0）→ fill → 寄生提取/GDS。
- die 1128.42 × 1128.42 µm（1.273 mm²），核心设计面积 489,833 µm²（39% 利用率），最终 DEF 728,407 components（含 filler）、356,180 nets。
- 最终产物（同一版图版本）：`6_final.gds` sha256 `8c2798f7…`、`6_final.def` `edf57fbb…`、`6_final.v`/`6_final_lec.v` `2d80425b…`、`6_final.spef` `c1e2a87c…`、`6_final.cdl` `5676b994…`。
- **天线/DRC 修复（L3 关键）**：原 Nangate45 LEF 无天线属性、tech LEF 无 antenna 规则。`physical/scripts/gen_antenna_lef.py` 从 GDS 推导每个输入 pin 的 `ANTENNAGATEAREA`（poly∩active 面积）与 `ANTENNADIFFAREA`（nplus∩active−nwell），生成带每层 `ANTENNAAREARATIO 300` 的自定义 tech/macro LEF 并接入流程。OpenROAD 自动 insert jumpers 不满足 KLayout deck 的整网连通语义，因此改用 **diode-only** `repair_antennas`：GRT 插入 1,792 个二极管，PAR=270 预插 75 个，post-DRT hook 插入 24 个，再对 KLayout 残余 3 条输入网（`llr_in[961]`、`llr_in[2588]`、`llr_in[2537]`）做 post-route ECO 插入 3 个 `ANTENNA_X1`。最终 `6_final.def` 含 **1,894 个 `ANTENNA_X1` 二极管**。
- **布线后 STA（`6_finish.rpt`、`postroute_sta_sdf.log`）**：setup WNS 0/TNS 0，worst slack 最大 **+5.81 ns**，最小周期 4.19 ns（Fmax **238.80 MHz**），setup skew 0.27 ns；max_cap/max_slew/max_fanout **均为 0**。**hold 仍有 838 条违例，最差 −0.03 ns**（0.20 ns hold uncertainty 下未清零）。矢量无关功耗估计 **42.2 mW@100 MHz**（内部 24.3 + 翻转 7.33 + 漏电 10.6 mW；时钟树 13.8 mW）。
- **全芯片 DRC（KLayout FreePDK45_drc.py，未修改 deck，全部类别启用）**：**0 违规、0 豁免、0 跳过**；耗时 3,324.7 s，峰值 12.3 GB；报告 items=0。
- **门级等价性（Kepler Formal）**：综合网表 vs `6_final_lec.v`：**UNSAT / Circuits are IDENTICAL**（门级逻辑等价，不是晶体管级 LVS）。
- **后仿/门级仿真**：OpenSTA 由同一最终 ODB/SDC/SPEF 用 `write_sdf -digits 5` 生成 SDF（186,367,873 B）；`physical/scripts/sdf_to_timed.py` 生成 330,312 实例、25,668 寄存器、133,691 互连延迟线的 timed 网表。Verilator 5.032 零延迟门级仿真（330,312 实例，Yosys Liberty 单元模型）在 5 组展开核向量（`unr_single_noiseless`、`unr_zero`、`unr_single_4db`、`unr_extreme`、12 帧 `unr_overlap`）全部 PASS（延迟 46 拍、输出间隔 50 拍）。**SDF 时序门级仿真未完成**：Icarus 12 `vvp` 在约 100 万 functor 网表的 initialization events 阶段挂起；Verilator `--timing` 展开 48.5 万带延迟 assign 需 >6.4 GB 内存，在 15 GB 主机并发任务下被终止。
- **LVS**：自写 FreePDK45 KLayout LVS deck（`physical/lvs/FreePDK45_lvs.py`；NMOS_VTL/PMOS_VTL，poly∩active 栅，cont/via/metal1–10 连通，well→VSS/VDD）在 8 个标准单元（INV_X1、NAND2_X1、DFF_X1、AOI211_X1、XOR2_X1、TINV_X1、TBUF_X1、SDFF_X1）及 2-cell 层次化用例上全部 **netlists match**；全芯片 LVS 未运行（无官方 Nangate45 LVS deck，15 GB 主机内存/时间限制），不宣称晶体管级 clean。

**验证结果图.**

![灵活核 FER/BER 曲线（定点 vs 浮点）](./assets/fig_fer_ber_flex.png)

![展开核 FER 曲线与量化步长扫描](./assets/fig_unrolled_curves.png)

![量化误差](./assets/fig_quant_error.png)

![延迟/周期曲线](./assets/fig_latency.png)

![SCF 尝试次数分布](./assets/fig_scf_attempts.png)

**最终版图与关键路径示意.**

![最终版图总览 — final-eco-v3](./assets/layout_final_all.png)

![详细布线视图 — final-eco-v3](./assets/layout_routing.png)

![时钟树版图视图](./assets/layout_clocks.png)

![最差保持时间路径视图](./assets/timing_worst_path.png)

## 结果与限制（Results and limitations）

### 论文指标对照表（按 spec.yaml）

| 指标（spec） | 工况 | 论文指标 | 本工作结果 | 是否达标 | 依据/说明 |
|---|---|---:|---|---|---|
| SC 延迟 | (1024,512), SC | 1833 cycles | 1841 cycles（优化版；基线 2081） | 接近未达（+0.4%） | 定点 RTL 仿真，含冻结前缀跳过优化 |
| SC 编码吞吐 | 336 MHz | 187.6 Mb/s | 186.9 Mb/s（公式：1024×336 MHz/1841） | 接近未达（−0.4%） | 公式换算，非 28 nm 实测 |
| SC 能耗 | 0.9 V, 336 MHz | 95 pJ/bit | 目标工艺受阻 | 未达标/受阻 | 同工艺功耗不可得；Nangate45 矢量无关估计不可比 |
| SCF 最坏延迟 | T=8 | 14664 cycles | 14728 cycles（1841×8） | 接近未达（+0.4%） | 定点 RTL 仿真 |
| SCF 最坏吞吐 | T=8 最坏 | 23.5 Mb/s | 23.36 Mb/s（1024×336 MHz/14728） | 接近未达（−0.6%） | 公式换算 |
| SCL 延迟 | L=4 | 2408 cycles | 2361 cycles（优化版；基线 2601） | 达标/更优（−1.9%） | 定点 RTL 仿真 |
| SCL 编码吞吐 | 308 MHz | 130.9 Mb/s | 133.6 Mb/s（1024×308 MHz/2361） | 达标/更优（+2.1%） | 公式换算 |
| SCL 能耗 | L=4 | 178.1 pJ/bit | 目标工艺受阻 | 未达标/受阻 | 无多 corner/功耗活动签核，异工艺不可比 |
| 展开核延迟 | (1024,869) 系统码, II=50 | 283 cycles | 46 cycles（K=6 分组全展开流水） | 架构不同，不可直接比较 | 全展开 K=6 流水 LAT=46，非论文 283 拍部分流水 |
| 展开核吞吐 | 451 MHz, II=50 | 9233.8 Mb/s | 结构支持 II=50；Nangate45 布线后 Fmax 238.8 MHz；100 MHz 仿真 2.05 Gb/s，理论 ~4.9 Gb/s | 未达标 | 451 MHz 与目标 28 nm 工艺不可达；Fmax 238.8 MHz |
| 展开核功耗 | 0.9 V | 10.6 mW | 42.2 mW @100 MHz（Nangate45 最终版图矢量无关估计） | 不可比/未达标 | 异工艺、默认活动率估计，含时钟树 13.8 mW |
| 展开核能耗 | 0.9 V | 1.15 pJ/bit | ~20.6 pJ/bit（42.2 mW / 2.048 Gb/s 估算） | 不可比/未达标 | 异工艺与矢量无关估计 |

### 最终版图验收摘要（展开核，Nangate45，final-eco-v3）

| 检查项 | 结果 | 状态 |
|---|---|---|
| KLayout FreePDK45 全芯片 DRC（全类别、无豁免/跳过） | 0 违规；报告 items=0 | **通过（代理工艺）** |
| OpenROAD 详细布线 DRC | 0 违规 | 通过 |
| setup 时序 @10 ns（布线后提取） | WNS 0/TNS 0；worst slack +5.81 ns；Fmax 238.80 MHz | 通过 |
| max cap / slew / fanout | 0 / 0 / 0 | 通过 |
| hold 时序 | 838 条违例，最差 −0.03 ns（0.20 ns uncertainty） | **未闭环** |
| 天线二极管 | 1,894 个 `ANTENNA_X1`；所有天线规则清零 | 通过 |
| 门级 LEC（Kepler Formal） | UNSAT / IDENTICAL | 通过（门级） |
| 零延迟门级回归 | 330,312 实例；5 组向量含 12 帧 overlap PASS | 通过 |
| 最终版图 SDF 生成 | OpenSTA `write_sdf` 输出 186 MB | 通过 |
| SDF 时序门级仿真 | 未完成（Icarus vvp 初始化挂起 / Verilator 时序展开内存超限） | **未完成/未宣称** |
| 全芯片晶体管级 LVS | 自写 deck 已通过 8 单元 + 层次化验证；全芯片未运行 | **未宣称** |
| 灵活核 PnR（571k cells） | 未执行 | **未完成** |

**未解决问题与限制.**
- 目标授权 28 nm FD-SOI PDK 缺失；不宣称同工艺频率、功耗/能耗、DRC/LVS 或温度稳定性签核。Nangate45 仅单典型角（25°C、1.1 V）。
- hold 未闭环：在 SDC 0.20 ns hold uncertainty 下有 838 条最差 −0.03 ns 的违例（setup/cap/slew/fanout 均为 0）。
- 完整 SDF 时序门级仿真未完成；时序证据来自同版图 SDF 生成、布线后 STA 与零延迟门级回归。
- 全芯片 LVS 未运行，仅验证了自写 deck 在标准单元和层次化小网表上的器件/引脚提取。
- 灵活核 571,265 cells 的物理实现不在本次交付内。
- 论文冻结码本未公开，使用 PW 构造导致 FER 绝对位置与论文有差异；展开核为 K=6 分组全展开（LAT=46），不是论文 283 拍部分流水。
- 最终 DRC clean 仅适用于 Nangate45 FreePDK45 KLayout deck 下的最终版图版本；本文所有检查/指标均对应同一 `final-eco-v3` 哈希。

## 复现与许可（Reproduction and licensing）

**复现（本地、脱敏路径口径）.** 设计仓库包含：`model/`（黄金模型与曲线）、`rtl/`、`tb/`、`sim/vectors/`、`synthesis/`、`constraints/`、`physical/designs/nangate45/polar_unrolled/config.mk`、`physical/scripts/`（天线 LEF 生成 `gen_antenna_lef.py`、`ant_patch.tcl`、`ant_diode_repair_grt.tcl`、`ant_diode_repair_drt.tcl`、`preempt_ant_patch.tcl`、`eco_add_diodes.tcl`、`run_pnr_ant3.sh`、`run_finish_after_eco.sh`、`postroute_sta_sdf.tcl`、`sdf_to_timed.py`）、`physical/lvs/FreePDK45_lvs.py` 及 `Makefile` 入口（`model`/`sim`/`regression`/`synth`/`sta`/`pnr`/`report`）。主要验证流程：本地 podman EDA 容器内 `bash scripts/run_regression.sh`；展开核天线清零流程 `gen_antenna_lef.py` → `run_pnr_ant3.sh` → `eco_add_diodes.tcl` → `run_finish_after_eco.sh` → `make drc`（KLayout FreePDK45）；后仿 `postroute_sta_sdf.tcl` 与 Verilator 零延迟门级回归；单元/层次化 LVS 使用 `physical/lvs/FreePDK45_lvs.py`。原始网表、GDS/ODB/SPEF、PDK 文件、完整日志与论文 PDF 保留在本地，不随本报告公开；仅分享本报告及派生图。

**致谢与许可.** 论文引用：Giard、Balatsoukas-Stimming、Müller、Bonetti、Thibeault、Gross、Flatresse、Burg，*PolarBear: A 28-nm FD-SOI ASIC for Decoding of Polar Codes*，IEEE JETCAS 2017，DOI `10.1109/JETCAS.2017.2745704`。所用开源 EDA 工具及链接见上表，遵循各自许可。Nangate45/FreePDK45 学术 PDK 与标准单元库按其开放学术条款使用；不包含授权代工厂 PDK、专有单元库、论文 PDF、原始波形或凭据。报告文本、模型、RTL 与脚本为本复现工作的原创内容；复用请保留第三方署名与许可声明。
