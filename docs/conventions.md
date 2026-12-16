# 复现约定（模型与 RTL 共用）

1. 码长 N=1024，n=10。
2. 冻结位：polarization weight（PW），β=2^(1/4)，weight(i)=Σ_{j=0}^{9} bit_j(i)·β^j（bit 0 为 LSB）。按 (weight, index) 升序排序取最大的 K 个为信息位。
   - (1024,512) SC: K=512，首个信息位 b=127，冻结簇 FC=52，L_SC 公式=1833（与论文 Table I 一致）。
   - (1024,512)+CRC-8: K=520（载荷 512 + CRC 8），b=127，FC=50。
   - (1024,869) 系统码: K=869，b=55，FC=29，L_SC 公式=1975（论文 5/6 为 1991，差异因冻结集构造不同）。
   - 论文未给出冻结集；选择 PW 作为公开可复现构造，并固定输出 frozen_mask 文件（results/frozen_masks.json）。
   - 可配置核通过 frozen_mask[1023:0] 输入支持任意冻结集（1=冻结）。
3. CRC-8：poly=0x1D7（x^8+x^7+x^4+x^2+x+1；移位实现用 0xD7），init=0x00，refin=false，refout=false，xorout=0x00。CRC 附加到载荷末尾（MSB 先传）；在信息位索引升序中，前 k_payload 位为载荷、最后 8 位为 CRC，因此串行 CRC 在解码结束时寄存器应为 0。
   - 标准校验向量：对 ASCII "123456789" 的 CRC-8/0xD7/init0 = 见 model 测试记录。
4. BPSK/AWGN：bit 0→+1，1→−1；y=x+n，n~N(0,σ²)，σ²=1/(2·R·Eb/N0)，R=k_payload/N；LLR=2y/σ²（正 LLR 判 0）。Eb/N0 按载荷信息比特计（(1024,512) R=0.5；(1024,869) R=869/1024）。
5. 量化：Qi=内部 LLR 位宽，Qc=信道 LLR 位宽；有符号补码对称饱和范围 [−(2^(w−1)−1), +(2^(w−1)−1)]。信道 LLR：q=clip(rint(LLR/Δ), −lim, lim)（ties-to-even，Δ=1.0 基线；Δ 可配置用于量化步长扫描）。内部 F/G 结果饱和到 Qi 位。灵活核 Qi=6,Qc=6；展开核 Qi=5,Qc=4。
6. F/G（min-sum）：F(a,b)=sign(a)·sign(b)·min(|a|,|b|)；G(a,b,u)=sat(b+(1−2u)·a)。浮点参考 F 用精确 boxplus（2·atanh(tanh(a/2)tanh(b/2))），G 相同线性式。
7. SCL 路径度量（8 位无符号饱和 0..255）：对每个信息位，候选比特 b 与硬判决 h 相同则 PM'=PM，否则 PM'=min(PM+|LLR|,255)。候选索引 c=2·slot+b；按 (PM', c) 升序取前 L 条。冻结位不分支、PM 不变。
   - 末尾：通过 CRC（寄存器=0）的路径中取 PM 最小（并列取 slot 较小）；若无路径通过，取 PM 最小者并置 crc_ok=0。
   - L=4，8 位 PM；L=1 等价 SC。
8. SCF：T=8 次尝试（首次为普通 SC）。首轮记录 T−1=7 个最不可靠信息位（|叶子 LLR| 最小，并列按解码顺序），后续尝试分别翻转第 j 个；CRC 通过或次数用尽停止；全部失败时输出最后一次尝试结果且 crc_ok=0。attempts_used 为实际尝试次数（1..8）。
9. 延迟/吞吐：每帧按 1024 编码比特计（吞吐=N·fclk/cycles），净吞吐另按载荷位（512 或 869）去 CRC 计。SCF 平均/最坏分别统计。两种码不混用同一工作点。
10. 测试种子：官方种子 616；所有采样记录 seed、样本数、模型版本/提交。
