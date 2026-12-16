# 功能验证记录

工具：Icarus Verilog 12.0，(podman 容器 localhost/openic-digital:0.1.0)
黄金模型：model/polar_model.py（灵活核）、model/unrolled_model.py（展开核）
固定种子 616；全部向量由对应定点模型生成并保存于 sim/vectors/。

## 灵活核（flex_decoder，1024 固定参数）
编译：`iverilog -g2012 -o sim/flex.vvp rtl/flex_decoder.sv tb/tb_flex.sv`
协议：frame_ready=1 后连续 1024 拍送入 llr_valid/llr_in（6 bit 补码）；输出 bits_out[1023:0]（u 向量估计，冻结位 0）、crc_ok、attempts_used。

定向/随机向量（全部 PASS，见 results/logs/regression.log）：
- case_sc_zero / case_sc_noiseless / case_sc_rand / case_sc_extreme：SC 全零、非零合法码字、6 dB 随机、±31 极值。
- case_scf_hi / case_scf_retry(att=2) / case_scf_exhaust(att=8, crc_ok=0) / case_scf_max / case_scf_tie_zero：SCF CRC-8, T=8。
- case_scl_hi / case_scl_zero / case_scl_fallback(crc_ok=0) / case_scl_tie_zero / case_scl_extreme：SCL L=4, CRC-8，包含并列度量、无候选通过回退。
- rand_sc_0..2 / rand_scf_0..1 / rand_scl_0..1 / rand_sc_mask（任意冻结集）：随机回归。

测得的单帧周期（含 1 拍 ST_CHK 输出检查状态，从最后输入拍到 out_valid）：
| 模式 | 基线 RTL | 冻结前缀跳过优化 RTL | 论文参考（Table I/III） |
|---|---:|---:|---:|
| SC (1024,512) | 2081 | 1841 | 1833 |
| SCF 每次尝试 (T=8 最坏) | 2081 (16648) | 1841 (14728) | 1833 (14664) |
| SCL (L=4, CRC-8) | 2601 | 2361 | 2408 |
SCL 额外 520 拍 = 信息位叉乘/排序/状态复制（CRC 模式 520 信息位）。随机冻结集因首个信息位靠前，优化周期仍为 2081。

## 展开核（unrolled_decoder，(1024,869) 系统码 fast-SSC）
编译：`iverilog -g2012 -o sim/unr.vvp rtl/unrolled_decoder.sv tb/tb_unrolled.sv`
参数：Qc=4 信道 LLR，Qi=5 内部 LLR，width5 饱和 [-15,15]，PW 冻结集（155 冻结位），fast-SSC 依赖图 289 个 op：72 node(F/G/combine)、37 Rate-1、15 SPC(4)、12 Rep(4/8)、9 Rate-0。流水切分 K=6：135 个跨级寄存器（20,960 位），最长流水延迟 LAT=46 拍。
接口：llr_in 为 1024×4bit 并行总线（4096 bit），in_valid 单拍启动，frame_ready 指示可接收；out_valid 后给出 1024 bit 估计系统码字与 869 bit 载荷。

向量（全部 PASS）：
- unr_single_noiseless / unr_zero / unr_extreme / unr_single_4db：单帧功能。
- unr_overlap：连续 12 帧、每 50 拍注入，输出顺序一致；首帧延迟 46 拍，相邻输出间隔恒为 50 拍。

## 回归脚本
`bash scripts/run_regression.sh` 编译并运行全部 case_*/rand_*/unr_* 向量，输出 results/logs/regression.log 与 results/regression_summary.json。
