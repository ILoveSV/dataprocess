# 12 月 3 日横向扫描静态留出与移动回放（2026-12-03）

本说明为 2026-12-07 依据本目录既有 CSV 与对应脚本补齐的索引摘要，未重新读取原始 TDMS 或修改结果表。

## 1. 范围与数据

- 以原采样率（400 kSa/s、0.1 s Hann 窗）流式提取 20 条 12 月 3 日 5 楼横向扫描记录（`quality.csv` 240 行，即 20 文件 × 12 通道；`windows.csv` 52,128 窗）。
- 涵盖静态多位置特征汇总（`static.csv`，216 行）、整记录静态位置留出验证（`static_holdout.csv`，216 行）与 2 条移动记录的探索性时序回放（`moving_replay.csv`，632 行，含 `CH8` 与 `ordinary line` 两模式）。

## 2. 静态位置留出汇总（`static_holdout.csv`）

| 模式 | `response absolute` | `response relative` | `pre only`（激励前对照） |
|---|---:|---:|---:|
| `CH8` | 17/18 (94.4%) | 12/18 (66.7%) | 2/18 (11.1%) |
| `ordinary line` | 10/18 (55.6%) | 8/18 (44.4%) | 5/18 (27.8%) |
| `all line` | 11/18 (61.1%) | 10/18 (55.6%) | 6/18 (33.3%) |
| `ordinary broad` | 17/18 (94.4%) | 11/18 (61.1%) | **16/18 (88.9%)** |

**口径与边界提醒**：`ordinary broad` 在仅用激励前 `pre only` 数据时即达到 16/18 (88.9%)，而扣除前段后的 `response relative` 降至 11/18 (61.1%)，说明绝对宽带特征强烈受背景/采集批次混杂影响；`CH8` 在 `pre only` 为 2/18、`response relative` 为 12/18。移动回放（`moving_replay.csv`、`moving_response.png`）属于探索性输出，不作为已验证的在线定位指标。

## 3. 主要产物与复算脚本

- 表格：`quality.csv`、`windows.csv`、`static.csv`、`static_holdout.csv`、`moving_replay.csv`。
- 图像：`static_line_positions.png`、`moving_response.png`。
- 对应脚本：`scripts/analyze_lateral_20261203.py`、`scripts/score_lateral_20261203.py`。
