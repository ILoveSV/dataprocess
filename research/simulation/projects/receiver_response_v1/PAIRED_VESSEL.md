# 水下潜体上的轴系与运动感应算例

## 工程与基准

采用 research/01_vessel_background/iccp_v1/models 的 submarine_iccp_base_10A.mph 作为起点。水下潜体长 50 m，中心浸深 20 m，海水电导率 4 S/m。保持四个阳极的电流和为 10 A，水面电位经 PairedAir.java 传到空气域。虚拟球半径 1 mm。老工程的螺旋桨与水下潜体等电位。新工程用独立的桨电位和有限轴系电阻，因此全部差分均在相同网格、相同回路内进行。新增参数仅作规定工况，无实艇参数标定。

PairedVessel.java 与 PairedAir.java 为最终计算程序。基础网格和局部加密网格各自独立比较，后者把桨面网格尺寸上限改为 0.23 m，在运动区域增加 0.85 m 的局部尺寸约束，并将尺寸表达式采样间隔调整为 2 m。空气网格固定。paired_mesh.csv 记录节点坐标和四面体连接表的哈希值。仅采用 pairedout.log 中各组内部网格匹配的结果，先前分批的 vessel、phases 和 swirl 试算不参与差分。

在本目录用 PowerShell 7 和 COMSOL 6.4 顺序运行下列命令。复算应使用副本，并调整 PairedAir.java 的 ROOT 指向副本中的 research 目录。原始 ICCP 文件不改动，输出的同名 paired 文件会更新。

    comsolcompile.exe PairedAir.java
    comsolcompile.exe -classpathadd . PairedVessel.java
    comsolbatch.exe -np 8 -classpathadd . -inputfile PairedVessel.class -batchlog paired.log *> pairedout.log
    python paired_results.py

使用 Python 3、NumPy、Matplotlib 和宋体。直接用已有 pairedout.log 运行最后一步即可重绘审阅图。


## 轴系电阻与回流

定义 I_p 为从桨流入水的电流，Vm 为水下潜体电位，Vp 为螺旋桨电位。保持原钢表面极化关系，桨表面改用 Vp−V 计算极化电流。两个全局约束为

    I_steel + I_p + I_ICCP = 0
    Vp - Vm + R_s I_p = 0

选取 R_s = (1 + 0.5 cos θ) mΩ。五个不同的电阻工况对应每隔 45° 取样的八个相位。以各分量在八个相位上的离散余弦系数构成基波峰值矢量，再求模。对称性来自规定电阻与静态回路，不能据此确定实际相位滞后或转频。加密网格的极值工况仅用来核对同一半极差。若用时间替换转角，还需要给出转速及电准静态适用条件。

## 规定水体运动

以艇艏为 x 正向，在桨后水域设置局部轴对称速度扰动。流区中心 x = −48 m，轴向半长 L = 20 m，半径 A = 8 m，中心与水下潜体同深。记 Z = z + 20 m，X = (x + 48 m)/L，q = (y² + Z²)/A²，F = max(0,1−X²−q)。先规定包含轴向流与补偿回流的无散场

    ux = −U F³(F−4q)
    uy = −4U F³ y X/L
    uz = −4U F³ Z X/L

再加绕 x 轴的旋流 (0,−Ω Z, Ω y)，其中 Ω = U √7 (7/6)³ F³/A。旋流最大速度为 |U|。取 B = (0,0,−40 μT)，在海水域内施加 Je = σ u × B。正向、反向及半幅采用相同电路和相同几何。这里直接指定速度场，未求解螺旋桨转动、湍流、自由表面或磁场反作用。

无旋流组是特殊的零外场检验。令 ψ = −U A² F⁵/20，则上述轴向与补偿回流速度可写为 curl curl (ψ e_x)。常量 B 下，div(u × B) = −∇²[B·curl(ψ e_x)]。相应电位增量 −B·curl(ψ e_x) 在运动区外为零，且运动区与所有固体边界、水面分离。数值上该组外部差值应随离散误差减小，不能用它推断任意尾流的信号大小。含旋流组打破这一抵消条件。

## 输出

- paired_circuit.csv 包含工作电位、钢与桨电流、电流和轴系电压残差以及水面映射值。
- paired_heights.csv 对应 x=0 m、y=20 m、六个接收高度的电荷差矢量。
- paired_line.csv 为 y=20 m、z=1 m、x 从 −120 至 80 m、间距 2 m 的空气侧电位和电场。
- paired_sources.csv 记录各测点轴系基波、半极差与运动感应增量的模。电荷单位 C，电位 V，场强 V/m。
- iccp_air_paired_*.mph 为新增的独立求解工程，原工程未覆盖。

## 本轮结果

14 组工况全部闭合，电流平衡残差最大绝对值 2.67e−14 A。基础网格、局部加密网格的水域自由度为 310943、766639。空气域固定为 134647 自由度。以整条测线上各测点的三分量拼接成矢量，取两网格差的二范数与加密解二范数之比，轴系半极差为 0.605%，含旋流工况为 1.85%。

- 轴系基波峰值最大采样值在 x = −28 m，为 1.5502e−22 C。回流由 3.8021 A（0.5 mΩ）降至 3.6896 A（1.5 mΩ）。
- 含旋流工况在 x = −58 m 取得最大采样值，基准和局部加密网格分别为 7.2874e−24、7.3810e−24 C。无旋流补偿回流对照的最大残差由 2.6995e−26 降至 2.7518e−30 C。
- 局部加密针对水域，空气域网格没有独立加密。测线上局部起伏和最大采样值的位置仍受空气域离散与 2 m 取样步长影响，不宜据此断言连续场的精确峰位或外推实际探测距离。


## 第3章第3节云图与电流扫描

以已保存的 ref 解为起点，重算 0、10、5、20 A 四档（分别保存为 iccp_air_paired_数字_base.mph）。水域重建网格，因此只在四档之间差分。轴系和运动增量使用原 14 组中的配对解。field_audit.csv 中 HASH 行依次为工况、水域节点和四面体哈希、空气域节点哈希。CHECK 行依次为工况、两金属电位、钢和桨盘电流、电流和轴系压降残差。复算命令接在前述步骤后面。

    comsolcompile.exe -classpathadd . FieldMaps.java
    comsolbatch.exe -np 8 -classpathadd . -inputfile FieldMaps.class -batchlog maps.log *> mapsout.log
    python field_maps.py

PowerShell 7 下使用 UTF-8 重定向。无 mapsout.log 时，最后一步直接使用已归档 field_samples.npz 及 paired_circuit.csv、paired_heights.csv。WET 为 y=0 纵剖面，AIR 为 z=1 水平面，列方向 x 从 −100 至 60 m，行方向 z 从 −50 至 0 m 或 y 从 −50 至 50 m。样本形状为 101 × 161 × 分量，依次为电位、电场三分量，WET 另有速度三分量，均用 SI 单位，非水域点以 NaN 表示。几何图按计算尺寸示意。论文 PDF 图保存在 thesis/论文终稿/figs/sub_*.pdf。
