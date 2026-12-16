# 论文分析：PolarBear (JETCAS 2017, DOI 10.1109/JETCAS.2017.2745704)

来源：本机 paper/1708.09603v2.pdf（arXiv:1708.09603v2，2017-09-01，12 页）。
官方规格：openic-challenges@9dc420c2 digital/JETCAS-2017-616/0.2-draft/{TASK.md,spec.yaml}（0.2-draft, schema 0.3）。
注：spec.yaml 记录正式版 14 页、sha256 e4d22e…；当前仅有 arXiv v2 12 页版本，内容/章节一致，版本差异记录于此。

## 论文贡献
1. 28 nm FD-SOI CMOS 实测芯片，含两个正交目标译码器：
   - 灵活译码器（flexible decoder，常规 Vt，0.44 mm²，标准单元 0.29 mm²，密度 65%，寄存器存储占 26%）：支持 SC / SC-Flip / SCL 三种算法，码率任意，非系统与系统码，列表 L∈{1,2,4}（Lmax=4），Tmax=32，CRC 长度 4/8/16 运行时可配。L=1 等价 SC。
   - 完全展开部分流水 fast-SSC 译码器（unrolled decoder，低 Vt，0.35 mm²，密度 64%）：固定 (1024,869) 系统码，Eb/N0=4 dB 设计点，II=50，延迟 283 CC，Qi.Qc=5.4。
   - TCU（0.13 mm²，寄存器存储，三组信道 LLR bank 与估计码字 bank，串行接口）、CGU（0.006 mm²，FLL 960 kHz–1.275 GHz）。
   - 裸片 1.47 mm²（1400 µm × 1050 µm），core 0.93 mm²，整体密度 62%。
2. 首个硅验证 SCF 与 SCL 极化码译码器；提出适用于 SC/SCF/SCL 的延迟节省技术（跳过首个信息位前的冻结位计算，相当于部分 SSC/Rate-0 剪枝）。
3. 量化：灵活核 Qi.Qc=6.6、8 bit 路径度量，在 FER=10^-3 处相对浮点编码损失 0.13 dB（R=1/4）到 <0.05 dB（高码率）；展开核 Qi.Qc=5.4，FER=10^-4 或 BER=10^-6 处损失 <0.13 dB。

## 算法与约定
- 极化编码：x = u·F^⊗n，F=[[1,0],[1,1]]；冻结位 0。系统极化码同 FER，需 re-encoding 得信息位。
- SC：顺序估计 û；比特通道映射 LLR 2's complement。
- SCF：首轮 SC 同时用插入排序器记录 T−1 个最不可靠信息位判决（最小 |LLR|）；CRC 失败后重跑并逐次翻转第 j 个最不可靠位；最坏延迟 T·L_SC。
- SCL：最多 L 条路径；路径度量排序器为剪枝 radix-2L 排序器；CRC 逐路径并行计算，选通过 CRC 的最佳度量路径；若全失败取最佳度量路径（无候选通过时回退）。LLR 排序在 SCF 用 T−1 项并行插入排序（初值最大 |LLR|）。
- CRC 表（Table II）：4 bit: x^4+x+1；8 bit: x^8+x^7+x^4+x^2+x+1（0x1D7）；16 bit: x^16+x^12+x^5+1。SCL/SCF 使用 CRC-8；对 (1024,869) 添加 8 CRC 位使系统码率保持 869/1024（有效载荷 869 + CRC 8 → 信息位 877）。SCL 可禁用 CRC。
- 延迟公式（paper eq. 2）：L_SC = 2N + (N/64)log2(N/256) − Σ_{i=0}^{log2 N} floor(b/2^i)·ceil(2^i/64)，b=首个信息位索引，P=64 半并行。N=1024 基础 2080。
  - 用 PW(β=2^(1/4)) 构造 (1024,512) 冻结集，b=127，修正项 247 → 1833，与 Table I 精确吻合。
- SCL：L_SCL = L_SC + L_sort，L_sort = k + FC（k 信息位数，FC 冻结位簇数）。
- SCF：L_SCF = T·L_SC。
- 吞吐 Tx = N·fclk / Lx；SCF 最坏吞吐 = 187.6/8 = 23.45→23.5 Mbps（Table III）。
- 展开核吞吐：TU-SC = N·fclk / I；451 MHz, I=50 → 9233.8 Mbps。

## 论文性能参考（spec.yaml 指标）
| 指标 ID | 工况 | 论文值 | 出处 |
|---|---|---:|---|
| sc_cyc | (1024,512), 0.9V, 336MHz | 1833 cycles | Table III SC |
| sc_rate | 同上 | 187.6 Mb/s | Table III SC |
| sc_energy | 同上 | 95.0 pJ/bit | Table III SC |
| scf_max | CRC8, T=8, 336MHz | 14664 cycles | Table III SCF |
| scf_floor | T=8 最坏吞吐 | 23.5 Mb/s | Table III SCF (W-C) |
| scl_cyc | CRC8, L=4, 0.9V, 308MHz | 2408 cycles | Table III SCL |
| scl_rate | 同上 | 130.9 Mb/s | Table III SCL |
| scl_energy | 同上 | 178.1 pJ/bit | Table III SCL |
| unrolled_cyc | (1024,869) 系统, 0.9V, 451MHz, II=50 | 283 cycles | §IV-C Table IV |
| unrolled_rate | 稳态 | 9233.8 Mb/s | Table IV |
| unrolled_power | 工作功耗 | 10.6 mW | Table IV |
| unrolled_energy | 每编码比特 | 1.15 pJ/bit (表 IV 记 1.2) | §IV-C p.625 |

### Table I 延迟（不同码率）
| R | SC | SCL | U-SC |
|---|---:|---:|---:|
| 1/4 | 1577 | 1887 | - |
| 1/2 | 1833 | 2408 | - |
| 2/3 | 1896 | 2644 | - |
| 3/4 | 1960 | 2783 | - |
| 5/6 | 1991 | 2899 | 283 |
| 5/6 unrolled 吞吐 | 9233.8 Mbps @451MHz; | 功耗 10.6mW | 能耗 1.15pJ/bit |

### Table III 关键对比（(1024,512) 8-bit CRC）
SC: 0.9V 336MHz, latency 1833 CC, T/P 187.6 Mbps, power 17.8 mW, energy 95.0 pJ/bit
SCF T=8: 0.9V 336MHz, worst 14664 CC, worst T/P 23.5 Mbps, power 17.9 mW, energy 95.5 pJ/bit (avg @4dB)
SCL L=4: 0.9V 308MHz 2408 CC 130.9 Mbps 23.3 mW 178.1 pJ/bit; 1.3V 721MHz 1568 CC 306.8 Mbps 128.3 mW 418.3 pJ/bit
FER @4dB (1024,512): SC ~1e-5, SCF ~1e-7, SCL ~7e-8.
Fig. 2/3: (1024,869) SC/SCF(T=8,16)/SCL(L=2,4,8,32) FER curves with CRC-8; Fig. 9/12 quantization impact.

## 架构要点（用于 RTL 对照）
- 灵活核：1 个信道 LLR bank，Lmax 个内部 LLR 与部分和 bank，Lmax 路径存储 bank，Lmax 个 decoder core；SC/SCF 用 1 个 core；SCL 至多 Lmax 个；路径度量排序器与 LLR 插入排序器；指针存储低复杂度状态复制 [12]；控制器同时做串行 CRC。
- 延迟节省：跳过首个信息位前的冻结位计算（本文参数 b=127）。
- 关键路径：SCL L=4：路径度量寄存器→metric sorter→PSN→path memory 寄存器；SC/SCF/L=2：内部 LLR 寄存器→PE→PSN→path memory 寄存器。
- 展开核：fast-SSC（Rep/SPC/Combine）完全展开部分流水，Rep 最大长度 8、SPC 最大长度 4，大量时钟门控（寄存器几乎无 enable），关键路径：LLR 寄存器→SPC4 专用译码器→比特估计寄存器。
