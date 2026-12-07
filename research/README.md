# 研究资料汇总：源模型、传播映射与 COMSOL 仿真

更新：2026-12-07（保留 2026-09-28 舰艇背景专项与 2026-10/11 月新增模型记录，补充 11 月底虚拟接收球统一对比入口）。实测数据跨批次分析在 [analysis](../analysis/README.md)，按日期实验批次在 [experiments](../experiments/README.md)。

## 1. 当前论文主线入口（第 2–3 章核心依据）

| 主题 | 入口 | 说明与边界 |
|---|---|---|
| **虚拟接收球跨场景对照（最新）** | [receiver_response_v1](simulation/projects/receiver_response_v1/README.md) | 1 mm 浮置中性导体球三轴电荷差 $\mathbf{b}$；涵盖 50 m 通用潜艇（浸深×高度）、V13 水泵电缆、方形/圆桶电化学、水塔针板/双圆柱、空气桌面及解析/网格核验；不含实测绝对灵敏度反演 |
| **COMSOL 仿真工程总目** | [simulation/README.md](simulation/README.md) | Java 源程序、导出表与数值核验说明（含 `tower_4t_geometry`、`receiver_response_v1`、早期 V10/V13/V14/V2/V4）；求解后的 `.mph` 留本地 |
| **理论计算与解析核验** | [theory/README.md](theory/README.md) | 统一源项、传播核与量级计算脚本及说明 |
| **理论复核材料（11.25）** | `theory_review_20261125/` | 11 月底理论公式与口径核查记录 |
| **三维潜艇 ICCP 初版（10.18）** | [01_vessel_background/iccp_v1/README.md](01_vessel_background/iccp_v1/README.md) | 独立阳极、材料极化与浮动金属回流约束初版；与单位电流旧模型并行保留 |
| **文献与阅读笔记** | [literature/README.md](literature/README.md) | 来源文献与本文结论分开管理 |

## 2. 9 月底研究链条审查与舰艇背景专项（基础台账）

| 分区 | 入口 | 用途 |
|---|---|---|
| 链条审查与边界 | [方向与证据连接](00_chain_review/研究链条审查与推进依据_20260928.md) | 可成立主线、关键断层与停止条件 |
| 条件映射与分解 | [条件映射与差模/共模分解](00_chain_review/理论连接与量级核验_20260928.md) | 既有模型后处理核验；不等于物理标定 |
| 文献台账 | [文献与证据台账](00_chain_review/文献与证据台账_20260928.md) | 原始文献核查范围、已有证据与缺口 |
| 源强与输入核验 | [源强依据与实验输入核验](01_vessel_background/source_constraints/源强依据与实验输入核验_20260928.md) | 文献定量边界与旧模型 I/V 缩放核查 |
| 通用潜艇 DC 模型 | [舰艇背景理论与建模说明](01_vessel_background/舰艇背景理论与建模说明.md) · [GenericSubmarineDC.java](01_vessel_background/GenericSubmarineDC.java) · [数值结果与核验](01_vessel_background/数值结果与核验.md) | 50 m 通用艇体水中传导 + 空气静电基准模型 |
| 实验映射保留资料 | [02_experiment_mapping/README.md](02_experiment_mapping/README.md) | 早期通用源距离曲线与实验映射材料 |
| 既有 COMSOL 大工程索引 | [existing_comsol_model_index.csv](existing_comsol_model_index.csv) · [material_manifest.csv](material_manifest.csv) | 29 个历史 MPH 索引与 305 份集中资料核验清单（快照位于 `archive/material_snapshot_20260927`） |

## 3. 使用边界

- 虚拟接收球给出的 $\mathrm{C}$、$\mathrm{C\ RMS}$ 与 $\mathrm{C/V}$ 分别对应给定条件下的准静态差、交流有效值或单位差模传递系数，**不是同口径现场绝对量，不能直接给不同场景排强弱**。
- 通用潜艇采用规定平衡源–汇与单位电流归一化驱动，不代表某具体型号实艇的绝对场强或实测探测距离。
- 桌面 1.6 m / 4 m 与满水塔针板 / 双圆柱四点在两套网格间变化 16.7%–57.0%（未过 5% 收敛门槛），引用时须保留两套网格跨度。
- `archive/material_snapshot_20260927` 为 2026-09-27 冻结快照，不自动同步；当前建模与参数以 `research/` 为准。
