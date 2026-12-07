# 4 吨水塔与空气桌面：四套三维几何

根据现场照片搭建。两个水塔场景复用塔体和接收点，另有两套尺寸相同的装置放在空气中的桌子上。每套只放一种装置。仅创建几何，无物理场、网格、研究或求解。

后续补建：[空气标定与两种满淡水水塔接收球工程](receiver_models/README.md)，独立保存，不覆盖以下原始场景。

| 场景 | COMSOL 工程 | 剖视与细节 |
|---|---|---|
| A：密封方舱 | [tower_4t_cube.mph](tower_4t_cube.mph) | [场景剖视](cube_scene.png) · [方舱针与板](cube_detail.png) |
| B：自动放电装置外壳 | [tower_4t_dual_cylinder.mph](tower_4t_dual_cylinder.mph) | [场景剖视](dual_cylinder_scene.png) · [双圆柱外壳](dual_cylinder_detail.png) |
| C：桌面密封方舱 | [tabletop_cube.mph](tabletop_cube.mph) | [桌面剖视](tabletop_cube_scene.png) |
| D：桌面双圆柱外壳 | [tabletop_dual_cylinder.mph](tabletop_dual_cylinder.mph) | [桌面全景](tabletop_dual_cylinder_scene.png) |

## 水塔尺寸和坐标

- 水塔底面中心为原点，向上为 +Z，朝照片前方的接收器为 −Y。塔身外径暂取 1.72 m，不含凸筋；总高 2.10 m。保留简化的收肩、顶盖和九圈加强筋，壳厚暂取 12 mm。直筒内腔几何容积约 4.02 m³，不等于实测装水量。未放置水体实体或指定液面。
- 两套内装件的几何中心都在塔轴线上，位置为 (0, 0, 1.00) m。
- 场景 A：方舱外边长暂取 300 mm、壁厚 8 mm。内部用简化针杆与锥尖对着下方金属板，仅表示零件位置。工程里的方舱保持封闭。
- 场景 B：按照片做下粗上细的竖直双圆柱。下段外径 150 mm、高 220 mm；上段外径 120 mm、高 270 mm；壁厚暂取 4 mm。只做壳体和外部连接环，不建内部针尖、线路或电源。
- 接收点是独立的几何点，位于 (0, −2.86, 0.90) m。从探测器所在一侧的塔身外壁起算 2.00 m，接收高度 0.90 m 为暂估。剖视图中的红球只标记接收点，不表示探测器尺寸，也不保存在正式模型中。

未复刻环境墙、地面设备和管线。剖切只用于预览，正式工程的水塔外壳不切开。估算尺寸可在 COMSOL 的「全局定义 → 参数」中修改后重建几何。

## 空气桌面尺寸和坐标

- 桌面暂取 0.90 m × 0.55 m，离地 0.80 m，配四条简化桌腿。装置底面直接贴桌面，不设悬浮间隙。方舱中心高 0.950 m，双圆柱外壳组合中心高 1.045 m。
- 装置的尺寸和细节与水塔版共用同一套参数与几何定义。方舱剖切仅用于图片，正式工程保留完整密封外壳。双圆柱仍只做外壳和连接环。
- 保留正前方 2.00 m 接收点，改从装置最前外缘起算，不是从桌沿或装置中心起算；离地 0.90 m。红球仍只是预览标记。
- 空气为开放背景，未画有限空气域，也无水塔、水体及其他现场设备。

生成脚本：[Tower4tGeometry.java](Tower4tGeometry.java)、[TabletopGeometry.java](TabletopGeometry.java)。使用 COMSOL 6.4 的 `comsolcompile` 先编译水塔脚本以提供公共几何，再用 `comsolcompile -classpath . TabletopGeometry.java` 编译桌面脚本。通过 `comsolbatch -np 4 -graphics -3drend sw -inputfile TabletopGeometry.class` 构建并导出桌面工程与预览；此命令不覆盖水塔工程。
