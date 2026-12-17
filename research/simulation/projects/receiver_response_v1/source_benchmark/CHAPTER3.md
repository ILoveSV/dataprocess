# 第三章有限元验证

使用 COMSOL 6.4。初次补算加载已有 uniform_sphere_check.mph 重新划分三档网格，并调用 LayeredPropagation.build(700,1.3,.065,.5) 重新求解分层场。为独立复算，ChapterThree.java 内嵌了相同的球体和分层模型构建代码。计算日志中三档球的自由度分别为 17505、27977、55073，分层模型为 2973484。

在本目录使用 Python 3、NumPy、Matplotlib 和宋体运行以下命令即可从本次保存的数据重画五张图并导出测线。

    python verify_figures.py

重新求解可在 PowerShell 中运行以下命令，COMSOL 的 bin/win64 需在 PATH 中。

    comsolcompile.exe ChapterThree.java
    comsolbatch.exe -np 4 -inputfile ChapterThree.class -batchlog solve.log *> samples.log
    python verify_figures.py samples.log

chapter3_samples.csv.gz 按首列区分记录，坐标单位为 m。CHECK 为球面最大单元尺寸（mm）、半球电荷差、净电荷、解析电荷差（C）。tri 为每个三角形的三个顶点坐标。sphere 为 1.002 mm 半径处的坐标和 ε₀Er（C/m²）。wet、dry 为剖面坐标及电位（V）。air_line 为测线坐标、电位（V）和三个场分量（V/m）。

verification_line.csv 中的 ref 列采用镜像级数计算。vector_error_pct 为差矢量的模与解析矢量模的百分比。图中实线为解析解，散点为有限元结果。球面近场图左侧为解析等势线，积分使用实际球面。分层模型扩域与加密对照沿用 layered_propagation_charge.csv 中的 base、fine 和 wide 四测点数据，变化量以后一组矢量模为分母。
