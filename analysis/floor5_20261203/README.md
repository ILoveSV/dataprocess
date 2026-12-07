# 5 楼双接收机方位与移动扫描分析（2026-12-03）

本说明为 2026-12-07 依据本目录既有 CSV 与对应脚本补齐的索引摘要，未重新读取原始 TDMS 或修改结果表。

## 1. 样本与实验结构

来源路径见 `inventory.csv`（共 155 条记录，`errors.csv` 为 0 条错误），对应 12 月 3 日 5 楼测试的 AM16 与 PM20 两场次、TC1 与 TC2 双接收机及 5 条单通道源表记录（`source_meter.csv`）：

| 场次 | 设备 | `background` | `static` | `periodic` | `continuous` | `empty` |
|---|---|---:|---:|---:|---:|---:|
| AM16 | TC1 | 4 | 18 | 4 | 0 | 1 |
| AM16 | TC2 | 4 | 18 | 4 | 0 | 0 |
| PM20 | TC1 | 18 | 21 | 4 | 8 | 0 |
| PM20 | TC2 | 18 | 21 | 4 | 8 | 0 |

双机时间配对见 `pairing.csv`（58 对，记录了 `tc1_minus_tc2_s` 启动时间差）。

## 2. 关键留出对照摘要（必须与 `pre` 激励前段成对判读）

### 单机静态位置留出（`static_single_holdout.csv`，468 行）
| 场次 / 设备 | 特征模式 | `absolute` 命中 | `delta` 命中 | `pre`（激励前）命中 |
|---|---|---:|---:|---:|
| AM16 / TC1 | `ordinary line` | 18/18 (100.0%) | 16/18 (88.9%) | 5/18 (27.8%) |
| AM16 / TC1 | `CH8` | 10/18 (55.6%) | 10/18 (55.6%) | 4/18 (22.2%) |
| AM16 / TC2 | `CH8` | 17/18 (94.4%) | 12/18 (66.7%) | 2/18 (11.1%) |
| AM16 / TC2 | `ordinary line` | 10/18 (55.6%) | 8/18 (44.4%) | 5/18 (27.8%) |
| PM20 / TC1 | `ordinary line` | 12/21 (57.1%) | 7/21 (33.3%) | **18/21 (85.7%)** |
| PM20 / TC2 | `CH8` | 11/21 (52.4%) | 14/21 (66.7%) | 6/21 (28.6%) |
| PM20 / TC2 | `ordinary line` | 11/21 (52.4%) | 6/21 (28.6%) | 10/21 (47.6%) |

### 双机配对与左右方向判别（`static_paired_holdout.csv`、`direction_fixed.csv`）
- 振幅归一化空间模式左右方向检查（`direction_fixed.csv`，72 行）：TC1 在 `on` 段 17/18 (94.4%)、但 `pre` 段同样达 17/18 (94.4%)；TC2 在 `on` 段 18/18 (100.0%)、`pre` 段 14/18 (77.8%)。
- 配对留出（`static_paired_holdout.csv`）在 AM16（每组 7 对）中 `pre` 段亦可达 4/7–6/7，PM20（每组 10 对）在 `delta` 特征下仅 1/10–3/10。

**口径与边界提醒**：多个场次的激励前 `pre` 段分类率已显著高于随机水平（甚至超过激励段），提示静态位置标签可能同时混杂了采集顺序、环境背景或基线慢漂；**本目录结果不能直接用作通用测向或无背景混杂的定位证明**，引用时必须连同 `pre` 段与 `delta` 对照一并报告。

## 3. 主要产物与复算脚本

- 表格：`inventory.csv`、`pairing.csv`、`group_features.csv`、`static_single_holdout.csv`、`static_paired_holdout.csv`、`direction_fixed.csv`、`direction_moving.csv`、`direction_receiver_ratio.csv`、`continuous_approach_depart.csv`、`continuous_motion.csv`、`source_meter.csv`。
- 图像：`static_both_receivers.png`、`direction_spatial_patterns.png`、`direction_receiver_ratio.png`、`dual_receiver_dip_occupancy.png`、`continuous_motion.png`、`continuous_approach_depart.png`、`source_meter.png`。
- 对应脚本：`scripts/scan_floor5_20261203.py`、`scripts/compare_floor5_20261203.py`、`scripts/check_floor5_direction_20261203.py`。
