# 环境与工具版本记录

日期：2026-12-16

## 运行环境
- Linux x86_64 主机（6 核 / 15 GiB RAM），Podman 容器中运行 EDA 工具。
- 容器镜像：基于 OpenROAD-flow-scripts 固定 base digest 与 `openic-eda/digital/Dockerfile` 本地构建的 `localhost/openic-digital:0.1.0`。
- 开源 EDA 工具版本：
  - OpenROAD / OpenSTA / OpenRCX：26Q4-3723-ge545fa7c8a
  - Yosys：0.68+post；ABC：yosys-abc（Yosys 0.68）
  - Icarus Verilog：12.0
  - Verilator：5.032
  - KLayout Python 模块 + ORFS `FreePDK45_drc.py`
  - Kepler Formal：随 ORFS 工具链打包
  - cocotb 2.1.0、pytest 9.2.0、Python/NumPy/Matplotlib

## 工艺与库
- 目标论文工艺为 28 nm FD-SOI，授权 PDK 不可得，且工具链无开源 28 nm PDK。
- 采用开放学术 Nangate45 / FreePDK45 45 nm PDK 作为代理工艺，仅典型角 25°C / 1.1 V（无多 corner/温度）。
- 标准单元库、Liberty、GDS、LEF、CDL 由 ORFS `platforms/nangate45` 提供。

## 文件校验
- 论文 arXiv v2（12 页）SHA256：`41659be436450910d53de43c1190c7d0bb0353bb069c928a750fe5e4479db155`。
- 参考赛题：`openic-challenges` 固定版本 `9dc420c2`（digital/JETCAS-2017-616/0.2-draft）；`openic-eda` `51a6f5eb`。
- 说明：论文正式 IEEE 14 页版本未取得；仓库不包含论文 PDF、PDK 文件或凭据。
