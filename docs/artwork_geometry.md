# Artwork 三维几何与原生文字

## 入口与坐标

用 `examples/render_artwork.py` 渲染 [最小场景](../examples/specs/projected_solids.json)。原有 `items` 仍使用以点为单位、原点在画板左上角的二维坐标。可选的 `solids` 使用统一的右手模型空间。保存源 JSON 以便调整三维尺寸、姿态、机位和灯光，AI 文件内各可见面可继续用 Illustrator 路径工具编辑。

| 字段 | 含义 |
| --- | --- |
| `camera.eye`、`target`、`up` | 世界坐标中的视点、目标、向上方向。默认 `up = [0, 0, 1]` |
| `camera.projection`、`center`、`scale` | `orthographic` 或 `perspective`。`center` 是主点。正交用点/模型单位，透视用焦距点数 |
| `camera.near` | 透视近裁平面距离，默认 `0.01`，穿过或位于其后时预检会失败 |
| `solid.id`、`kind`、`layer`、`fill` | 稳定 ID、`arrow` 或 `cuboid`、图层、RGB 基色 |
| `solid.origin`、`axis`、`normal` | 尾端中心、前进方向、用于确定绕轴旋转的法向提示。长度沿轴增加，宽度和厚度关于轴对称 |
| `solid.length`、`width`、`thickness` | 正数模型尺寸。箭头增加 `head_length < length` 和 `head_width > width` |
| `solid.turn_degrees` | 箭头轴身转向角，默认 0 表示直线。正负值分别向局部左右侧弯曲，绝对值为 0.1–150°。轴身弧长为 `length - head_length`，箭头沿轴身终点切线延伸，弯曲半径须大于半个箭头头宽 |
| `lighting.direction`、`ambient` | 世界空间中从表面指向光源的方向，及 `(0, 1]` 的环境光。各面共用该设置 |
| `occlusions[].back`、`front` | 可引用实体或现有二维对象的 ID；组级冲突会在绘图前报错 |

直线和弧形箭头由统一轮廓挤出。两个端盖共享轴身与箭头的边界拓扑。弧形轴身按至多 5° 的步长采样圆弧，再投影成闭合的矢量面。编译器用相机方向判定可见面，用投影重叠区域的深度排序同一实体的侧面。输出是具名分组下的闭合、无描边填色面。完全或局部遮挡时，后方已投影路径仍保留完整锚点。移动或隐藏前景可恢复其可见性。[透视弧形箭头样例](../examples/specs/projected_curved_arrow.json)

跨对象次序由 `occlusions` 声明。一个实体需有可行的整组次序。存在穿插、局部次序反转或透明材质时，需要专门的面级构造或手工蒙版。后向面保留在由源参数生成的模型中。当前三维弧形箭头位于任意姿态的单一平面。任意空间曲线扫掠、平滑曲面、隐藏线图示、三维相交裁剪和 Artwork 原生剪切编译待实现。二维 Bézier 箭头继续使用 `items`。

## 语义标签

一个标签使用一个 `kind: "text"` 的 Artwork item 或一个 FigureSpec `label`。使用 LF、CRLF 或 CR 表示换行，统一写入 Illustrator 的原生段落分隔符。

```json
{"text": "Recycled\nnutrients", "leading": 20, "paragraph_align": "center"}
```

Artwork 的 `align` 定位整块文字，`paragraph_align` 作用于框内各段。字号、字体、颜色与行距作用于同一 TextFrame。富文本 runs 使用换行归一化后的字符位置。使用 Illustrator 的 PostScript 字体名，字体回退以渲染警告报告。保持标签为文字对象，独立标签使用独立 ID。编辑时应能跨行移动光标、删除段落分隔符并继续输入。

SVG 输入支持将同一 `<text>` 内仅含显式 `x`、`y` 且等距的 `<tspan>` 合为一个文本对象。不同语义使用独立 `<text>`。对于不规则基线、旋转或复杂富文本，使用 Artwork 文本或单独检查导入对象。相关说明见 [SVG 导入](progressive_svg.md)。

## 验收

离线验证坐标、方向、实体拓扑、投影深度、可见面和堆叠计划。桌面验证读取原生锚点和文字内容，随后移动或隐藏遮挡对象并复原。在保存重开后再次检查路径可编辑性和跨段编辑。导出图应检查清晰度、布局和颜色边界。
