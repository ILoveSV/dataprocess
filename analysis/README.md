# 跨实验分析与验证证据索引

更新：2026-12-07。本目录集中保存按专题组织的分析报告、结果表、图和审计元数据；原始 TDMS、数组缓存与音视频保留在本地或外部备份，不纳入 Git。

**使用边界**：历史目录保留原样以供追溯，不代表旧结论自动覆盖较新的冻结口径或审计结论；最新全局状态见 [PROJECT_STATE.md](../PROJECT_STATE.md)，论文采用口径见 [中期汇报逐节评审](../deliverables/中期汇报_逐节论文评审_20261202.txt)。

## 1. 近期核心证据主线（2026 年 11–12 月）

### A. 背景结构、M/A/W 审计与空白抵消
| 专题 | 入口 | 核心内容与解释边界 |
|---|---|---|
| 全库 M/A/W 系统审计 | [maw_systematic_20261202](maw_systematic_20261202/README.md) | 17 日 519 条记录（200 条背景、5301.5 s）；量化记录内/同组重测/跨日差异；定位为质检与偏离提示，不替代专用分支 |
| 背景 M/A/W 通道辨识 | [background_maw_identity_20261126](background_maw_identity_20261126/README.md) | 100 次背景采集统计；M+A 在 TC2 同配置匹配 535/544 通道标签，但不代表可跨任意日期 |
| 空白背景相位抵消探索 | [blank_cancellation_exploration_20261202](blank_cancellation_exploration_20261202/README.md) · [blank_injection_validation_20261202](blank_injection_validation_20261202/README.md) | 按相位扣减固定空白模板使宽带 RMS 4.155→0.323 mV、保留 CH6 窄带差 5.683→5.684 µV；属离线零相位探索，11.30 负窗脉冲触发反升 |
| 周期/高频漂移与通道指纹 | [background_period_inventory](background_period_inventory/README.md)、[background_reliability](background_reliability/README.md)、[background_state_full_spectrum_20261126](background_state_full_spectrum_20261126/README.md)、[highband_drift_root_cause_20261126](highband_drift_root_cause_20261126/README.md)、[channel_frequency_fingerprint_20261125](channel_frequency_fingerprint_20261125/README.md) | 通道本征周期、高频漂移与背景状态谱结构 |

### B. TC 阵列输出表征模型
| 专题 | 入口 | 核心内容与解释边界 |
|---|---|---|
| **输出模型冻结版（正式口径）** | [MODEL_FREEZE.md](output_model_validation_20261201/MODEL_FREEZE.md) · [验证说明](output_model_validation_20261201/README.md) | 统一输出分解（周期模板 + 42.2 kHz 弱窄带复包络 + 水塔快恢复/海试 CH12 慢回升）；共同动力学参数与阈值转换未辨识 |
| 接收机响应模型证据 | [receiver_response_model_20261127](receiver_response_model_20261127/README.md) | 响应形态汇总与建模前置证据 |
| 支撑拆解子目录（12.01） | `intrinsic_pulse_formula_20261201/`、`response_dynamics_20261201/`、`time_structure_20261201/`、`raw_excursions_20261201/`、`audit_42k_cross_campaign/` | 本征脉冲拟合、恢复动力学、时间结构与 42 kHz 跨批次审计中间产物 |

### C. 多工况实测响应（水泵、电池/海试、方位/移动、水塔）
| 专题 | 入口 | 核心内容与解释边界 |
|---|---|---|
| 水泵扩样与去梳跨日验证 | [pump_expanded_20261130](pump_expanded_20261130/README.md)、[pump_comb_audit_20261130](pump_comb_audit_20261130/README.md)、[pump_comb_crossday_20261130](pump_comb_crossday_20261130/README.md)、[comb_retention_boundary_audit](comb_retention_boundary_audit/README.md) | 7 日 430 个已确认水泵 TDMS（949 评分窗 / 79 采集单元）；保留 7.31 TC2 跨日固定阈值失效反例 |
| 水泵频带与谱线边界探针 | [pump_onoff_evidence_20261126](pump_onoff_evidence_20261126/README.md)、[pump_ordinary_band_rms_20261126](pump_ordinary_band_rms_20261126/README.md)、[band_edge_tracking_20261206](band_edge_tracking_20261206/README.md) | 11.12 3 m 水泵 CH02 74.5 kHz 谱线跨固定带下界漂移的固定带 vs 峰追踪 RMS 对比 |
| 电池弱窄带与源表对照 | [battery_20261120](battery_20261120/REPORT.md)、[battery_narrowband_realtime_report_20261126](battery_narrowband_realtime_report_20261126/README.md)、[smu_comprehensive_20261124](smu_comprehensive_20261124/README.md)、[narrowband_transfer_20261124](narrowband_transfer_20261124/README.md) | 11.20 TC2 CH6 42.20–42.26 kHz 11/11 同向及源表单通道电流记录 |
| 方位、阵列与 12 月动态移动扫描 | [right_front_array_20261129](right_front_array_20261129/README.md)、[sea_angle_20261130](sea_angle_20261130/README.md)、[floor5_20261203](floor5_20261203/README.md)、[lateral_20261203](lateral_20261203/README.md) | 四角度/右前方阵列响应与 12.03 5 楼双接收机静态/横向/连续移动扫描（含 `pre` 段对照） |
| 水塔高压瞬态与低压窄带 | [seawater_tank_20261126](seawater_tank_20261126/README.md)、[tank_tc2_lowkv_audit_20261127](tank_tc2_lowkv_audit_20261127/README.md)、[tank_narrowband_20261125](tank_narrowband_20261125/README.md)、[tank_timed_20261125](tank_timed_20261125/README.md)、[tank_wavelet_array_20261125](tank_wavelet_array_20261125/README.md) | 区分高压多路同步强瞬态与低压局部弱窄带；无逐次击穿硬件同步真值 |
| DPS150 与 11 月电极前置排查 | [lowband_equivalence_audit_20261104](lowband_equivalence_audit_20261104/REPORT.md)、[electrode_mapping_20261105](electrode_mapping_20261105/REPORT.md)、[dps150_pause_diagnosis_20261105](dps150_pause_diagnosis_20261105/REPORT.md)、[dps150_timing_uniformity_20261105](dps150_timing_uniformity_20261105/REPORT.md) | 可控电源调制可行性、电极映射与时序均匀性审计 |

### D. 多分支因果识别与回放验证
| 专题 | 入口 | 核心内容与解释边界 |
|---|---|---|
| V0.4 活动时序与频带事件 | [realtime_response_v04](realtime_response_v04/REPORT.md) | 3 m 同步脉冲串独立空白标定（10/10 激励进入、0/4 空白进入）；探索性多路频带合并仍存在空白触发，不升级为报警 |
| V0.3 扩样形态判据 | [realtime_response_v03](realtime_response_v03/REPORT.md) | `synchronous_train` 脉冲串、CH6 42 kHz 专项读出与缓存核验 |
| V0.2 / V0.1 回放记录 | `realtime_response_v02/`、`realtime_response_v0/` | 详见主项目说明 [experiments/realtime_response/README.md](../experiments/realtime_response/README.md) |

## 2. 早期阶段分析归档（2026 年 7–9 月，追溯用）

| 环节 | 结果入口 | 解释边界 |
|---|---|---|
| 早期工况拆分、交叉校准与阴极实验 | [7.31](../experiments/20260731/EXPERIMENT_ANALYSIS_REPORT.md)、[8.6](../experiments/20260806/EXPERIMENT_ANALYSIS_REPORT.md)、[8.11](../experiments/20260811/EXPERIMENT_ANALYSIS_REPORT.md)、[8.11_2](../experiments/20260811_2/EXPERIMENT_ANALYSIS_REPORT.md) | 旧实验批次；两探测器应各对本机背景 |
| 导师建议方法与完整数据复核 | [第一轮](mentor_aligned_pre_electrochemical_v1/MENTOR_ALIGNED_EVIDENCE_REPORT.md)、[扩展轮](mentor_aligned_methods_v2/MENTOR_METHOD_EXPLORATION_REPORT.md)、[完整复核](mentor_aligned_raw_completion_v3/RAW_COMPLETION_REPORT.md)、[阴极复核](cathodic_mentor_methods_v1/CATHODIC_MENTOR_METHODS_REPORT.md) | 方法探索不等于已证实特定物理源 |
| 相干、检测功效与电极间距复核 | [相干审计](coherence_precision_audit_20260908/AUDIT_REPORT.md)、[结果及漏判](thesis_completion_20260908/RESULTS_AND_MISSES.md)、[9.18 间距复核](thesis_followup_20260915/研究进展与间隙检出分析报告_20260918.md) | 绝对输入解释须结合 9.28 源端口核验 |
| 9 月连续启停、通道诊断与识别候选 | [9.21 启停](../experiments/20260921_switching/9月21日新数据分析报告.md)、[逐通道诊断](20260922_channel_diagnosis/逐通道贡献与漏判诊断.md)、[基础识别](20260922_recognizer/使用说明与验证.md)、[健康融合](20260922_health_fusion/候选版说明.md) | 开发集探索结果，已被 11 月水泵扩样与 V0.4/V0.5 接续 |
| 9 月理论参考计算 | [background_field_reference_20260927](background_field_reference_20260927/README.md) | 已被 [receiver_response_v1](../research/simulation/projects/receiver_response_v1/README.md) 接续扩展 |
| 历史流水线汇总 | [legacy_pipeline](legacy_pipeline/README.md) | 早期紧凑产物，不作为当前结论入口 |
