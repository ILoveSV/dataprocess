# 放电装置与虚拟接收球

从已有水塔和桌面几何生成三个独立工程，原文件不覆盖。本轮建立外部空气、接收球与两套满淡水几何，未设置放电物理、材料属性、网格或求解。

| 工程 | 布置和现有实验信息 |
|---|---|
| [空气标定：双圆柱海试装置](air_battery_receiver.mph) | 接收球距装置前缘 1.6 m；把全局参数 `rx_distance` 改为 `rx_distance_far` 后重建几何，即切换为 4 m。8 V、16 V 是已知电池输入档位。 |
| [满淡水塔：针板方舱](full_freshwater_needle_plate_receiver.mph) | 复用密封方舱内的针尖与金属板；10 kV 记录为该工况的标称工作电压，未作为边界施加。接收球距塔身外壁 2 m。 |
| [满淡水塔：双圆柱海试装置](full_freshwater_battery_receiver.mph) | 复用白色双圆柱外壳，未假设内部电极几何。接收球距塔身外壁 2 m。用户报告未检出信号，原始记录目前未核验；不等于零源或零场。 |

三个场景的接收球半径均为 1 mm、球心离地 0.90 m。水塔内装置中心仍位于塔轴、离底 1.00 m。水域填到顶盖内侧（几何高度约 2.088 m，不另留塔顶空气层）；设备密封空腔不进水。淡水电导率暂记为 500 µS/cm，作为后续待赋值参数，而非实测值。外部空气域尺寸仅为建模初值，后续要进行外域敏感性检查。

双圆柱升压输出和回流路径未知，参数 `V_excitation_ref` 仅留作单位激励标度，没有施加到几何中的任何实体。取得信号源信息前，可以定义并比较明确假设下的归一化结果，不能将电池输入档位直接换算为实际放电端电压或电荷。

源程序：[BuildDischargeReceivers.java](BuildDischargeReceivers.java)。使用 COMSOL 6.4 的 `comsolcompile` 编译，然后运行 `comsolbatch -np 4 -inputfile BuildDischargeReceivers.class`。
