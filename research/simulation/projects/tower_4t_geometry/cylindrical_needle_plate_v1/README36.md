# 第 3.6 节与第 5.7 节复算

从仓库根目录运行 python research/simulation/projects/tower_4t_geometry/cylindrical_needle_plate_v1/results36.py 即可用 fields36.npz 和 peaks36.csv 重绘五图、输出 transfer36.csv、pulse36.csv、predict36.csv。需 NumPy、pandas、Matplotlib、宋体和 Times New Roman。加 --measure 时重新读取 analysis/high_voltage_20261210 下的 records.csv 和本地 cache/*.npz。背景只用 on 列，背景 off 列复制同一窗口。电压单位 V，档位 kV，时间窗按毫秒索引。

COMSOL 6.4 下先检查 CylindricalNeedlePlate.OUT 本机目录。编译父目录 Tower4tGeometry.java、本目录 CylindricalNeedlePlate.java 及 Pulse36.java，类路径含本目录、父目录及 COMSOL plugins/*。以 comsolbatch 先运行 CylindricalNeedlePlate.class 建立基础几何，再运行 Pulse36.class，标准输出保存到 Pulse36.out。对上述 Python 命令加 --extract 将该输出转换为场数据。提交的样本由分批求解合并，水塔含线仅保留端部封闭绝缘版本。合并后的 Java 入口一次运行全部工况。

A/W 为空气/水塔，L/N/S 为含线、去线、含线且针板等电位，B/F 为基础/加密网格，末尾数字为 Hz。RX、MAP、GAS 每行依次为三坐标（mm）、实电位（V）、三分量实场和三分量虚场（V/m），激励 1 V。PLATE 为板电位实部和针尖轴向位置参数（m）。MAP 按 101×181 排列，GAS 按 101×201 排列。短接算例指定电极电位，归一化电路在 Python 中积分，不求解等离子体形成。H2 不参与斜率拟合。
