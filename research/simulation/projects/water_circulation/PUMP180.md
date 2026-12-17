# 第 3.4 节 180 L 水循环计算

在本目录用 Python 3、NumPy、Matplotlib 和宋体运行 D:/Anaconda/python.exe draw_pump.py 可从 pump_samples.npz 重绘结果和 pump_points.csv。pump_checks.txt 留存参数、网格节点数和截面平均值。图中未对有起伏的测线作平滑。

## 复算

在工程副本运行。COMSOL 6.4，PowerShell 7。调整 Pump180.root 为本地 research/simulation 的绝对路径。输入为 models 下的 water_system_3d_minimal_electric_v13.mph、water_loop_streaming_potential_v7_solved.mph，以及 projects/receiver_response_v1 下的 iccp_air_paired_ref_base.mph。原始 V13 工程保留历史设置，Pump180、WaterView 均在重建前覆盖为 180 L。PipeMotion 读取原始 50 Hz 流场或本轮重算的 pipe30.mph。RollViews 同时负责水下潜体的三维视图，按实际几何边界分色。

    $bin='D:/COMSOL64/Multiphysics/bin/win64'
    foreach($name in 'Pump180','PumpCuts','RollViews','PipeMotion','WaterView'){
        & "$bin/comsolcompile.exe" -classpathadd . "$name.java"
        if($LASTEXITCODE){throw $name}
        $log=if($name -eq 'RollViews'){'Hydraulic.log'}else{"${name}Runout.log"}
        & "$bin/comsolbatch.exe" -graphics -np 8 -classpathadd . -inputfile "$name.class" -batchlog "${name}Run.log" *> $log
        if($LASTEXITCODE -or (Select-String -Path "${name}Run.log" -Pattern '运行 Java 类时出错|Error running java')){throw $name}
    }
    D:/Anaconda/python.exe draw_pump.py --parse
    Copy-Item sub3d.png ../../../../thesis/论文终稿/figs/sub_comsol.png
    Copy-Item water180.png ../../../../thesis/论文终稿/figs/pump180_geometry.png

## 样本口径

- 10B、10F、8B 分别代表 10 m 基准、10 m 局部加密和 8 m 外域。后缀 1 是 1 mHz 桶内准静态工况，其他为实际频率 Hz。13 m 试算矩阵异常，未采用。每组前 81 行为 d=0.50:0.05:4.50 m 的测线。10B 余下各行为 z=0.5 m 的 101 行 × 121 列平面，行沿 y、列沿 x。分量依次为电位模、三分量模、电位实部、y 向场强实部。百分变化分母为 10B。
- section50、section8000 和 section1 分别为电缆基波、单位共模和桶内运动感应的 151 × 151 截面，依次为电位实部、电位模和三分量模。roll 为桶内 121 × 101 纵剖面，依次为 x 和 z 速度、电位实部和 y 向场强模。
- pipe30、pipe50 是等效管 71 × 211 的速度模、压力、流动电位、电场模及前两个速度分量。mot30、mot50 使用同一水力解独立计算运动感应电位、横向电场及电场模。全部以 SI 单位存储。管内电位差没有直接并入空气测点，闭合回流由解析速度场规定，流量为参考工况。三种载波均采用 1 V 共模电压。
