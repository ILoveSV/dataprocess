# 分析与工具脚本导航

更新：2026-12-07。本目录现含约 300 个脚本，**保持原有文件名和导入关系不变**（不擅自重命名或迁移以免破坏历史报告里的复算命令与相互导入）。执行任何脚本前请先核对输入路径（部分脚本引用本机 `D:/Lab`、`E:/Lab` 或 `E:/水下信号探测`）。

## 1. 近期核心工作线脚本（2026 年 11–12 月）

| 主题 | 代表脚本（前缀 / 文件名） | 对应产出目录 |
|---|---|---|
| **M/A/W 全库背景与识别审计** | `maw_audit_inputs.py`、`evaluate_maw_systematic.py`、`summarize_maw_systematic.py`、`audit_background_maw_identity.py`、`background_maw.py` | `analysis/maw_systematic_20261202`、`analysis/background_maw_identity_20261126` |
| **空白背景相位抵消与注入检验** | `explore_blank_cancellation.py`、`validate_blank_cancellation_injection.py` | `analysis/blank_cancellation_exploration_20261202`、`analysis/blank_injection_validation_20261202` |
| **TC 输出表征与恢复动力学** | `validate_output_model.py`、`fit_intrinsic_pulse_formula.py`、`fit_narrowline_envelope.py`、`fit_sea_dip_recovery.py`、`fit_sea_recovery_dynamics.py`、`fit_shared_oscillator.py`、`verify_relative_narrowline_phase.py`、`resolve_response_dynamics.py`、`audit_time_structure.py`、`inspect_raw_excursions.py`、`receiver_response_evidence.py` | `analysis/output_model_validation_20261201`、`analysis/receiver_response_model_20261127` |
| **水泵扩样、去梳跨日与谱线追踪** | `pump_expand_quality.py`、`pump_expand_replay.py`、`pump_comb_audit.py`、`pump_comb_crossday.py`、`audit_comb_retention_and_boundaries.py`、`pump_onoff_evidence_audit.py`、`pump_ordinary_band_rms.py`、`probe_band_edge_tracking.py`、`audit_pump_3m_steps.py` | `analysis/pump_expanded_20261130`、`analysis/pump_comb_*`、`analysis/band_edge_tracking_20261206` |
| **方位阵列、源表与 12 月 5 楼扫描** | `right_front_array.py`、`right_front_rms_array_results.py`、`sea_angle_20261130_extract.py`、`sea_angle_20261130_analysis.py`、`smu_sea16_full_angle.py`、`scan_floor5_20261203.py`、`compare_floor5_20261203.py`、`check_floor5_direction_20261203.py`、`analyze_lateral_20261203.py`、`score_lateral_20261203.py` | `analysis/right_front_array_20261129`、`analysis/sea_angle_20261130`、`analysis/floor5_20261203`、`analysis/lateral_20261203` |
| **水塔、电池与跨批次 42 kHz 审计** | `battery_narrowband_realtime_report.py`、`audit_42k_cross_campaign.py`、`check_shared_42k_response.py`、`plot_tank_recovery_evidence.py`、`plot_midterm_response_evidence.py`、`build_sensor_model_figures.py` | `analysis/battery_*`、`analysis/tank_*`、`analysis/audit_42k_cross_campaign` |
| **SyncDAQ 现场打包与性能压测** | `package_syncdaq_monitor.py`、`package_syncdaq_runtime.py`、`bench_syncdaq_follow.py`、`package_response_performance_audit.py` | `deliverables/syncdaq_monitor_*` |
| **原始路径管理与预检** | `lab_raw_paths.py`、`tdms_preflight.py`、`reorganize_lab_raw_20261201.py` | 公共依赖模块 |

## 2. 早期实验与基础审计脚本（2026 年 5–10 月）

| 环节 | 入口 / 命名 | 数据需求与说明 |
|---|---|---|
| 动态通道质量与完整归档 | `channel_quality.py`、`exact_tdms_archive.py`、`exact_analysis_metrics.py` | 原始 TDMS；按文件/时间判断坏道 |
| 早期实验与工况/载波扫描 | `analyze_20260512_*`、`analyze_20260731_*`、`analyze_20260806_*`、`analyze_20261111_pump.py`、`analyze_20261112_pump.py`、`analyze_20261117_needle.py` | 对应批次原始数据或归档 |
| 阴极保护与 DPS150 前置检查 | `analyze_20260811*`、`analyze_cathodic_*` | 对应批次；不擅自修改间距标签 |
| 导师建议方法与数据复核 | `analyze_mentor_*`、`analyze_pre_electrochemical_dynamics.py`、`analyze_raw_completion_identifiability.py` | 读取原始/精简归档 |
| 9 月连续启停与识别候选 | `analyze_20260921_*`、`audit_20260921_switching.py`、`diagnose_20260922_channels.py`、`state_recognizer.py`、`health_fusion_recognizer.py` | 9 月连续记录及其缓存；不代表目标源检出 |
| 9 月理论推演与 COMSOL 辅助 | `background_field_reference_20260927.py`、`source_scale_groundwork_20260925.py`、`External*.java`、`Cathodic*.java` | 最新虚拟接收球程序在 `research/simulation/projects/receiver_response_v1/` |
| 资料归档与清单 | `archive_tdms_tree.py`、`build_preservation_manifest.py`、`collect_research_materials_20260927.ps1` | 不自动删除原始数据 |

> 最新源强/输入核验程序在 [source_constraints](../research/01_vessel_background/source_constraints)，链条核验在 [00_chain_review](../research/00_chain_review)，实时监测台主代码在 [experiments/realtime_response](../experiments/realtime_response/README.md)。
