# 实验批次与实时响应监测

更新：2026-12-07。本目录按采集日期保存实验报告、批次元数据和允许纳入版本管理的轻量结果；原始 TDMS、音视频、大型数组和完整缓存按 `.gitignore` 保留在本机或外部备份。跨批次对比与方法审计见 [analysis/README.md](../analysis/README.md)。

## 1. 实时响应监测子项目（V0.4 / V0.5）

| 项目 | 入口 | 说明 |
|---|---|---|
| **多分支因果回放与本机监测台** | [realtime_response/README.md](realtime_response/README.md) | 五分支并行识别、M/A/W 质检、本地 Web 监测台与实验性 SyncDAQ TDMS 写入跟随 |
| **现场部署与验收说明** | [realtime_response/FIELD_SETUP.md](realtime_response/FIELD_SETUP.md) | 实验机并发读取验收清单与精简依赖 `field_requirements.txt` |
| **实验室采集元数据台账** | [lab_metadata/README.md](lab_metadata/README.md) | 已确认探测器与实验记录元数据清单 |

## 2. 按日期组织的实验批次

| 批次目录 | 报告入口 | 主题概览 |
|---|---|---|
| `202611_tank_e` | [REPORT.md](202611_tank_e/REPORT.md) | 11 月水塔针板与海试样件实验汇总 |
| `20261117_needle` | [EXPERIMENT_ANALYSIS_REPORT.md](20261117_needle/EXPERIMENT_ANALYSIS_REPORT.md) | 针板放电实验分析 |
| `20261112_pump` | [EXPERIMENT_ANALYSIS_REPORT.md](20261112_pump/EXPERIMENT_ANALYSIS_REPORT.md) | 11 月 12 日水泵及距离/停机对照 |
| `20261111_pump` | [EXPERIMENT_ANALYSIS_REPORT.md](20261111_pump/EXPERIMENT_ANALYSIS_REPORT.md) · [LABELING.md](20261111_pump/LABELING.md) | 11 月 11 日水泵工况与人工标签规范 |
| `20260921_switching` | [9月21日新数据分析报告.md](20260921_switching/9月21日新数据分析报告.md) | 水泵连续启停切换记录分析 |
| `20260811_2` | [EXPERIMENT_ANALYSIS_REPORT.md](20260811_2/EXPERIMENT_ANALYSIS_REPORT.md) | 阴极保护高电流组（旧小间距实验） |
| `20260811` | [EXPERIMENT_ANALYSIS_REPORT.md](20260811/EXPERIMENT_ANALYSIS_REPORT.md) | 阴极保护第一组（旧小间距实验） |
| `20260806` | [EXPERIMENT_ANALYSIS_REPORT.md](20260806/EXPERIMENT_ANALYSIS_REPORT.md) | TC1/TC2 交叉校准与 VFD 载波扫描 |
| `20260731` | [EXPERIMENT_ANALYSIS_REPORT.md](20260731/EXPERIMENT_ANALYSIS_REPORT.md) | 早期水泵工况拆分实验 |
| `20260617` | `20260617/` | 最早期原始批次目录元数据（历史保留） |

> 注：11 月底至 12 月初的新增空气电池、海试方位（`11.20`/`11.24`/`11.25`/`11.30`）与 5 楼横向/连续移动（`12.03`）分析报告位于 [analysis/README.md](../analysis/README.md) 对应专题目录。历史目录名映射见 `../config/layout_migration_20260929.json`。
