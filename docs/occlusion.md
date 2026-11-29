# 遮挡感知的科研图复刻

## 如何从参考图建立对象

先看整图的投影、前后面、重复对象和跨区连接，在参考图坐标系中标出交叉区域。沿一条边或箭头从起点追到终点。利用 T 形交界、连续边的方向、线宽、轮廓和科学含义判定前景。相同颜色、包围盒相交和位于同一个面板都不足以单独证明遮挡。

给每个可独立移动的对象一个稳定 ID。能由轮廓和结构证明完整形态时，使用完整的路径、椭圆或矩形。三维物体可将投影面放在同一具名 group 内，保留各面的编辑能力。用包含关系表达面板和对象的归属，用路径端点表达连接。只有影响绘制先后的关系才写入 occlusions。深度次序在局部反转时，查明是否需要局部掩模。支持的 SVG 导入路径可承载原生剪切路径，须另行检查导入结果。

不确定两段是否相连时，保留可见段及其位置，并记录歧义。对称、透视或重复结构支持的手工推断，应在场景 note 中写下证据和不确定范围。避免把像素连通域数量直接当作物体数量。

基础几何和连续曲线用独立、完整的原生路径表达。混合描摹底稿中若同一轮廓已有完整路径，采用[语义几何预检](semantic_geometry.md)处理贴边的重复描摹，同时保留科学标记、剪切和遮挡关系。

## Artwork JSON

同一场景中的实体直箭头或长方体可用 `solids` 建模，共用摄像机和光照。遮挡关系可以引用三维对象的 ID，编译时解析到该对象的完整投影面。交替遮挡和三维相交需要单独建模为局部遮挡。见 [3D Artwork 契约](artwork_geometry.md)。

画板单位为点，原点位于左上。items 保留对象 ID、layer 和可选 group。每条 occlusions 记录使用 back 与 front 两个对象 ID，表示 back 在下方。算法将约束投影到它们首次分叉的容器，在图层、编组、同组对象各级进行稳定拓扑排序。互不相关的兄弟保留可行的原顺序。约束成环或必须将整个组放到另一组前后两侧时，预检会给出冲突容器。

开放的直线和带直线轴的箭头还可填写 completion。method 为 straight，visible_runs 是沿对象方向排列的多段实测坐标，evidence 记录关联依据，tolerance 是容许的垂直偏离，默认 0.5 点。渲染器保留可见锚点，在每对相邻段之间检查整条线宽是否落在已声明前景的覆盖范围内。目前能证明覆盖的形状包括不透明矩形、简单凸多边形和以保守内接多边形近似的椭圆。透空、圆角、透明或凹形遮挡不作为自动连接的证据。显式给出的完整几何仍可按关系堆叠。

完整案例见 `examples/specs/occluded_prism.json`。参考图 `examples/specs/occluded_prism_reference.png` 由独立的绘图过程生成。它包含穿过棱柱的水平箭头、与之交叉的竖直箭头以及遮住棱柱的前景粒子。

## 绘制与检验

```powershell
python examples/render_artwork.py examples/specs/occluded_prism.json --validate-only
python examples/render_artwork.py examples/specs/occluded_prism.json --output outputs/prism.ai --reference examples/specs/occluded_prism_reference.png
python examples/swarm_draw.py --scene-json examples/specs/occluded_prism.json --output-dir outputs/prism_swarm --cursors 4 --duration 5
```

核验分两步。首先从 Illustrator 读取对象名、种类、父组、图层、锁定与可见状态，并沿共同祖先检查实际兄弟次序。显式路径与补全路径还核对锚点和开闭属性。然后用同画幅、已配准的参考图检查轮廓交界、交叉点和露出区域。在 reference_probes 指定 label、画板 point 和可选的 RGB 通道容差。优先在可区分前景、背景的区域取点，同时检查遮挡的两侧。抗锯齿边界需结合放大预览判断。

渲染不符时先定位出错对象对。像素露出而对象次序正确时，检查前景轮廓、透明度与描边宽度。次序错误时修订对象关系或编组。关闭前景可见性后检查被遮挡对象的连续性，最后恢复可见性。独立采样点只代表被测位置。

实心三角箭头的中心线在语义场景中完整保留。绘制时只生成一条闭合轮廓，路径名仍为 SCI_PATH_ 加对象 ID。核验会把实际轮廓和控制柄与规划值比较。虚线箭头同时核对箭头所属编组和头部数量。
