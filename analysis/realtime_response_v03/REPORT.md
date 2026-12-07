# 扩样审计 V0.3

## 覆盖与口径

原始时域分支共 248 条：11.17 水塔 24、11.25 本地海试 98、11.30 两台 126。文件顺序读取，首 1.5 s 暂按启动前参考使用；无独立同步开关真值。同步脉冲门槛沿用原型（各路参考 99% 分位五倍、至少 20 mV 的相邻采样差，三路 1 ms 同窗，20 ms 聚类）。连续脉冲串为 1 s 内至少三个脉冲簇。相同 TC 或相同日期不意味着经过不同布置的独立验收。

频谱比较复用 25/30 日 233 份频谱缓存，剔除坏窗规则随来源标注：25 日为 RMS 代理、30 日有原始电压偏离检查。另登记 20 日、24 日电池、26 日海水、旧电化学和水泵已处理数据；全覆盖清单为 774 项，其中有未评分项，不等于 774 条原始回放。两种口径存在交集，不相加。水泵报告为历史留日评分的再汇总，模型不是新训的新日期盲测。

## 可用结果

- 水塔 15 kV 的 8/8 具有孤立型同步强瞬态，5/10 kV 合计 0/16；水塔 5 kV 有 3/8 反复下冲型候选，故单看下冲不能认定海试。11.25 海试高档 65/65 出现同步脉冲串，海试 8 V 的 15/15 未触发这三种时域形态。11.25 TC1 高档按原目录记录，部分 16v/20v 层级存在歧义。
- 11.30 海试 1.6 m 的 80/80 和 3 m 的 10/10 出现同步脉冲串；合并 25/30 日独立海试空白 54 条均未触发。3 m 各条首次串的第一簇在约 4.32–4.66 s。记录级有可重复触发，不能推出测距能力或实际开关延迟。15 kV 与海试训练样本均已参与历史探索，不能把本结果作为新批源分类。
- 25 日近距 8 V：任一路或 CH6 单带均 21/21，CH6 严格峰型 20/21。25/30 日空白有 49 条可评估，任一路单带 2/49，CH6 为 0/49。用 CH6 不替代其余频带探索。30 日 CH6 邻带共增 76/77 可评估；不是干净的 42 kHz 通断。
- 各日水泵性能保留在 expanded_archive/pump_historical_holdout.csv。例如留出 11.12 的 TC2 运行 27/28，非运行 72/77；7.31 运行 1/13，非运行 13/13。还不能对未知布置承诺同一阈值。

## 复算

```powershell
D:/Anaconda/python.exe -m experiments.realtime_response.expand_raw_morphology --all-local --output analysis/realtime_response_v03/scratch_morphology.csv
D:/Anaconda/python.exe -m experiments.realtime_response.expand_archive --output analysis/realtime_response_v03/scratch_archive
D:/Anaconda/python.exe -m experiments.realtime_response.plot_expanded analysis/realtime_response_v03
```
