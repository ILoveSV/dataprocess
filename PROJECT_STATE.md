# DataProcess 当前研究状态

更新：2026-12-07（同步 2026 年 11–12 月理论仿真、多工况实验、输出表征、实时回放监测与论文改写基线；9 月底目录迁移记录保留于文末）。

## 1. 当前主线与论文定位

按 2026-12-02 中期逐节评审与 2026-12-03 改写计划，当前研究与论文按以下定位推进：
**“模型给出可比较的物理量；实验建立输出响应模型；历史数据验证部分响应判据。”** 不把三项并列成果写成已打通的端到端绝对灵敏度预测，不将设备运行状态识别等同于水流或真实水下目标探测。

核心最新总控入口：
- 论文新版七章大纲：[outline-content.tex](thesis/论文终稿/outline-content.tex)（[outline.pdf](thesis/论文终稿/build/outline.pdf)）
- 论文正文工程：[main.tex](thesis/论文终稿/main.tex)（[main.pdf](thesis/论文终稿/build/main.pdf)）
- 中期汇报逐节评审：[中期汇报_逐节论文评审_20261202.txt](deliverables/中期汇报_逐节论文评审_20261202.txt)
- 硕士论文七章大改计划：[论文大改计划_依据中期汇报_20261203.txt](deliverables/论文大改计划_依据中期汇报_20261203.txt)
- 早期总体判断与证据边界（保留参考）：[论文总体判断与写作主线](docs/论文总体判断与写作主线.md)

## 2. 截至 2026-12-07 的主要进展

| 模块 | 最新核心成果入口 | 已成立内容 | 关键未闭合边界 |
|---|---|---|---|
| 源模型与虚拟接收球仿真 | [receiver_response_v1](research/simulation/projects/receiver_response_v1/README.md) | 统一源项与互易映射推导；以 1 mm 浮置中性虚拟接收球三轴电荷差 $\mathbf{b}$ 统一比较通用 50 m 潜艇（浸深×高度）、V13 水泵电缆、方形/圆桶电化学、水塔针板/双圆柱与空气桌面；均匀球解析差 0.83% | 虚拟球 $\mathbf{b}$ 到实测 TC 输出的传递函数 $T(\mathbf{b})$ 待辨识；桌面与满水塔代理两套网格变化 16.7%–57.0%（未过 5% 收敛线） |
| 全库背景与 M/A/W 审计 | [maw_systematic_20261202](analysis/maw_systematic_20261202/README.md) | 汇总 17 日 519 条记录（含 200 条背景、5301.5 s），量化记录内、同组重测、跨日/布置三层 M/A/W 差异；明确定位为背景质检与偏离提示，不门控专用分支 | 跨日与布置混杂；水泵融合在 11.12 掉点，暂不默认启用 |
| TC 阵列输出表征模型 | [MODEL_FREEZE.md](analysis/output_model_validation_20261201/MODEL_FREEZE.md)、[blank_cancellation_exploration_20261202](analysis/blank_cancellation_exploration_20261202/README.md) | 冻结统一输出分解：工作电平 + 通道本征周期模板（含共同节拍漂移）+ 弱窄带复包络（~42.2 kHz）+ 短时强瞬态/反复下冲恢复核；按相位空白抵消使空白宽带 RMS 由 4.155 降至 0.323 mV 且保留 5.683→5.684 µV 窄带平台差 | 共同动力学参数与弱到强阈值转换未辨识；11.30 离线抵消使 CH6 脉冲负窗触发由 39/800 升至 152/800，不混入因果回放性能 |
| 多工况实验与方位/动态扫描 | [pump_expanded_20261130](analysis/pump_expanded_20261130/README.md)、[right_front_array_20261129](analysis/right_front_array_20261129/README.md)、[sea_angle_20261130](analysis/sea_angle_20261130/README.md)、[floor5_20261203](analysis/floor5_20261203/README.md)、[lateral_20261203](analysis/lateral_20261203/README.md) | 7 日 430 个水泵 TDMS 扩样验证（949 窗 / 79 采集单元）；11.20/25/30 电池、方位与源表对照；水塔高压强瞬态与低压弱响应区分；12.03 5 楼双接收机静态/周期/连续移动扫描与激励前对照 | 7.31 TC2 跨日固定阈值失效（AUC 0.982 但 0.5 阈值平衡准确率 53.8%）；部分方位实验激励前（`pre`）分类已显著高于随机，提示批次/背景混杂；多批次缺少硬件同步的独立源端开关时标 |
| 多分支因果识别与监测台 | [realtime_response](experiments/realtime_response/README.md)、[realtime_response_v04](analysis/realtime_response_v04/REPORT.md)、[response_performance_audit_round1.md](docs/response_performance_audit_round1.md) | 五分支并行因果回放（同步瞬态/脉冲串、反复下冲、窄带/频谱、去梳水泵、未知偏离）迭代至 V0.4/V0.5；实现本地 Web 监测台与实验性 SyncDAQ TDMS 写入跟随，打包 Win64 独立运行包（`r4`） | 现阶段验证仍以历史开发集回放与回顾性留出为主；缺冻结后全新独立批次盲测；SyncDAQ 并发读写尚未在实验机完成现场验收 |
| 论文正文写作 | [thesis/论文终稿](thesis/论文终稿) | 新版七章大纲已对齐中期评审；`main.tex` 已有第 1 章、旧版第 2 章与 11 月 24 日版 `chapter04-experiments.tex` | `main.tex` 第 2 章尚未按新大纲拆分为第 2+3 章；第 3、5、6、7 章正文待按大改计划补齐并汇总统一结果主表 |

## 3. 当前工作优先级

1. **论文正文与结果主表优先（P0）**：按 [论文大改计划](deliverables/论文大改计划_依据中期汇报_20261203.txt) 固化统一结果主表（批次、分母、判据、真值等级），先对齐第 2、3 章，再集中补齐第 5、6 章与更新第 4 章。
2. **只做直接服务核心主张的补验（P1）**：如需补实验，仅聚焦两项——带独立同步源端记录的配对对照（标定输入—输出或真实延迟），以及冻结判据后的新批次独立盲测与实验机 SyncDAQ 并发读取最小验收。
3. **控制仓库碎片化与版本收口（P2）**：治理与清理步骤见 [仓库整理与债务清理方案](docs/repository/仓库整理与债务清理方案_20261207.md)；运行与修改边界继续严格遵守 [AGENT.md](AGENT.md)。

## 4. 历史阶段记录（2026-09-29 目录整理）

2026-09-29 完成实体目录归并：研究资料、实验批次、跨实验分析、论文、交付物、历史归档和本机文件分别进入 `research/`、`experiments/`、`analysis/`、`thesis/`、`deliverables/`、`archive/` 和 `local/`（2026-11-12 起 COMSOL 仿真统一归入 `research/simulation/`）。迁移清单见本机 `local/migration_20260929/manifest.json`，过程说明见 [迁移说明](docs/repository/本地目录归档整理_20260929.md)。9 月专项链条核验入口保留于 [研究链条审查](research/00_chain_review/研究链条审查与推进依据_20260928.md) 与 [源强依据核验](research/01_vessel_background/source_constraints/源强依据与实验输入核验_20260928.md)。
