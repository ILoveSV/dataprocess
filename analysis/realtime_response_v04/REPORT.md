# V0.4 活动时序与频带事件审计

## 3 m 同步脉冲串

用同设备同距离的独立空白前 5 s 标定，激励 10/10 进入活动状态，另用同组另一条空白标定的 4 条空白均不进入；与保留原启动参考假设的回放一致。1 s 内三个簇确认，0.8 s 无簇后退出。首簇 4.324–4.658 s，进入确认 4.5–4.9 s，首段末簇 8.952–9.422 s，退出确认 9.8–10.3 s。独立标定下 4 s 前和 10–14 s 均无簇，4–10 s 有 575 个簇；6 条在接近文件末尾另有活动。实际电源边沿未独立同步，不能把这些文件内时刻写成真实响应延迟。

11.20 和 11.24 的 32 条电池激励记录及 7 条独立空白，对同样的时域判据均没有脉冲活动；这不推翻早期窄带识别。另有 8.11.2 的 7 条电化学激励或开路对照和 2 条空白，在各自前 45 s 的可评分部分均未触发。此轮共 62 条原始记录；独立标定重跑的 14 条 3 m 记录已在其中，不重复计数。证据仍属于已有数据的开发审计。

## 探索性频带事件

要求同一频格、同一方向至少两通道同时支持，并再持续五个 0.1 s 窗；保留原始逐频带候选与事件摘要。这里的连续时间从粗候选自身通过连续窗门槛后开始计。

| 记录 | 粗候选条目 | 合并后多路频带事件 |
|---|---:|---:|
| 11.20 早期电池 | 996 | 43 |
| 11.20 独立空白 | 3508 | 80 |
| 11.30 45 度海试 | 500 | 3 |
| 11.30 同角度独立空白 | 0 | 0 |

显著压缩了输出，但早期空白仍可产生大量事件。同一规则下合并事件少不等于假阳性少，也不能把空白事件自动视为采集故障。不将全频事件升级为报警。11.20 的窄带 CH6 专项仍和通用扫描分开。

## 复算

```powershell
D:/Anaconda/python.exe -m experiments.realtime_response.validate_activity --output analysis/realtime_response_v04/activity_repeat.csv
D:/Anaconda/python.exe -m experiments.realtime_response.validate_activity --three-meter-independent --output analysis/realtime_response_v04/activity_independent_repeat.csv
D:/Anaconda/python.exe -m experiments.realtime_response.plot_activity analysis/realtime_response_v04
```
