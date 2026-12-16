# RTL 架构与接口说明

## 1. 灵活核 flex_decoder（可配置 SC / SC-Flip / CRC-aided SCL）

- 固定 N=1024，NL=10，P=64 处理单元（半并行），Qi=6 内部 LLR，Qc=6 信道 LLR，PMW=8 路径度量，Lmax=NB=4，Tmax=8，CRC-8（0xD7，init 0，MSB-first）。
- 端口：
  - `clk`, `rst_n`（低有效异步复位）
  - `mode[1:0]`：0=SC，1=SCF，2=SCL（SC 无 CRC；SCF/SCL 内置 CRC-8）
  - `frozen_mask[1023:0]`：1=冻结位（可在帧间配置；装载期间保持稳定）
  - `llr_valid`、`llr_in[5:0]`（有符号 6-bit 补码）：帧装阶段连续 1024 拍，每拍 1 个 LLR；首拍前需 `frame_ready=1`；加载期间 `frozen_mask` 必须稳定（用于统计首个非冻结位）
  - `frame_ready`：IDLE 状态为 1，表示可接收新帧
  - `bits_out[1023:0]`：估计的 u 向量（冻结位 0；CRC 模式最后 8 个信息位为 CRC）
  - `out_valid`：输出单拍脉冲（ST_CHK 后），`crc_ok`、`attempts_used[3:0]` 同拍有效。
- 存储：每个 path bank 有 4 个 LLR 存储区，按 37 行×64 lane 的 6-bit packed 行存放（row 0..15=root level10，16..23=level9，24..27=level8，28..29=level7，30..36=level1..0；level≤6 用行内双半区配对）。另含每 path 的 1344-bit 左部分和缓存 `lbmem`（按 level 对齐 64-bit 块）、1024-bit `uvec`、8-bit CRC、8-bit PM。
- 数据通路：64 路 PE 每拍并行执行一个 chunk 的 f/g（min-sum：`f=sign·min`，`g=sat(b±a)`），按 DFS 调度 F/G/Combine；部分和由组合级联更新（`casc` 链），s=1 节点将叶判决与 f/g 折叠在同一拍；SCL 在每个信息叶插入 1 拍 FORK（度量 fork、8 选 4 排序、跨 bank 状态复制）。冻结前缀延迟节省：当左子树区间 `[leaf_cnt, leaf_cnt+H)` 全部 `< first_idx`（首个非冻结位）时整子树跳过（置零 lb 缓存），SC 周期 2080→1840（不含输出检查拍）。
- 周期（TB 测量，从最后输入拍到 out_valid 拍）：
  - 基线：SC 2081，SCF 2081×尝试数，SCL 2601；
  - 优化后：SC 1841，SCF 1841×尝试数，SCL 2361。
- 关键路径（结构）：PE f/g 运算与前缀跳过判定、metric sort/FORK 复制 mux、行存储读 mux；详见 STA 报告。

## 2. 展开核 unrolled_decoder（专用 (1024,869) 系统码 fast-SSC）

- 由 `scripts/gen_unrolled_rtl.py` 从 PW 冻结集自动生成完全展开的 fast-SSC 空间数据流图：289 个 op（72 内部 node 的 F/G/Combine、37 Rate-1、15 SPC4、12 Rep4/8、9 Rate-0）。
- 量化：Qc=4 信道 LLR（饱和 [-7,7]），Qi=5 内部 LLR（饱和 [-15,15]）；Rate-1=符号判决，Rep=LLR 求和的符号，SPC4=硬判决加奇偶校验翻转最小 |LLR|（并列取最低索引），内部节点 f/g 饱和 5-bit。根 beta 即估计系统码字，`payload_out` 取 info 位置（PW 前 869 位）。
- 流水：按依赖深度 d 分组 stage=(d-1)/K，K=6；跨 stage 依赖信号加寄存器（`sr_*`），同 stage 链组合；报告 LAT=46 拍（由生成脚本计算，TB 实测 46）。支持每 50 拍启动一帧（II=50，帧间隔 ≥ LAT 即无重叠，输入寄存器保持当前帧；连续 12 帧 overlap 验证通过）。
- 端口：
  - `clk`, `rst_n`
  - `in_valid`（单拍脉冲），`llr_in[4095:0]`（1024×4-bit，第 i 个 LLR 在 `[i*4 +:4]`）
  - `frame_ready`（`~active`）
  - `bits_out[1023:0]` 估计码字；`payload_out[868:0]`；`out_valid` 单拍脉冲。
- 存储/面积：无显式 RAM，寄存器阵列 + 组合 fast-SSC 网络；Yosys/ABC 映射后报告标准单元面积见综合章节。
- 论文差异：论文展开核采用部分流水 II=50 且延迟 283 拍（帧间重叠）；本实现将 fast-SSC 图按 6 级组合深度切分，延迟 46 拍、帧间隔支持 ≥46（按测试条件 II=50 使用）。Nangate45 异工艺，Fmax 与论文 28nm 451MHz 不可直接比较。
