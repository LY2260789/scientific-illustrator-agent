# Illustrator 多鼠标集群演示

鼠标集群作为原技能的可选演示模式，通过 `examples/swarm_draw.py` 调用。原有 FigureSpec、渐进 SVG、直接生成及 GIF 回放仍使用各自入口。

两个过程展示功能各有独立入口。

| 功能 | 绘制过程 | 调用入口 |
| --- | --- | --- |
| 逐元素叠加 | 按 SVG 顺序逐个加入顶层图形单元，可调速度并导出 GIF | `progressive_svg.py --batch-size 1` |
| 多鼠标集群 | 多个彩色光标跟随各区域的图元，按空间批次推进整图 | `swarm_draw.py --cursors 12` |

两个入口都创建真实、可编辑的 Illustrator 对象。逐元素叠加的单元可以包含多个路径和完整文字块。鼠标集群由一个 COM 工作线程提交绘图批次，Python 叠加层同步展示多个光标。

新增入口将 SVG 图形或基础图元场景按空间位置分给 2–30 个彩色演示光标。每轮光标同时移动，随后提交这一轮的真实 Illustrator 矢量对象。基础图元模式中，光标沿对应元素的线条或轮廓移动，直接创建原生路径和文字。最终遮挡顺序由预先建立的空分组保留。

## 开始展示

在此技能目录运行以下命令。输出目录必须使用新名称。

先在桌面打开 Illustrator，再在普通终端运行演示命令。

```powershell
python examples/swarm_draw.py --output-dir outputs/swarm_01 --cursors 12 --duration 30
```

Illustrator 打开空白画板后，程序根据文档视图和原生画布坐标自动对齐，并在准备 3 秒后开始多光标绘图。需要让 Illustrator 位于前台。演示时保持窗口位置、缩放比例和画板位置固定。

录屏可以直接录制 Illustrator 所在屏幕。光标层支持鼠标穿透，切换到其他窗口时隐藏。按 Esc 停止，叠加层关闭后会等待正在执行的 COM 操作返回。

需要手动对齐时添加 `--manual-align`，然后在半透明对齐层上从画板左上角拖到右下角。手动对齐阶段默认在 180 秒后退出。

## 基础图元 COM 绘制

已有 `Artwork` 场景 JSON 时，使用以下入口。

```powershell
python examples/swarm_draw.py --scene-json "D:/artwork/scene.json" --output-dir outputs/native_01 --cursors 12 --duration 30
```

场景支持矩形、圆角矩形、椭圆、路径、原生端点箭头和可编辑文字。几何数据、文字及绘图函数在启动时一次载入 Illustrator，后续每轮只发送元素编号。结束时统一核对实际对象名称、数量、文字内容及栅格对象数量。

形状上的 `gradient` 字段创建原生线性渐变。起止点使用场景坐标，纵坐标向下，两点确定颜色过渡方向，填充覆盖完整形状。每条渐变色带作为一个完整路径提交，并核对其原生渐变填充、方向与色标。底部背景从顶部白色过渡到底边浅蓝。示例如下。

```json
{
  "gradient": {
    "start": [0, 0],
    "end": [200, 0],
    "stops": [
      {"offset": 0, "color": "#BDD0DF"},
      {"offset": 50, "color": "#FFFFFF"},
      {"offset": 100, "color": "#BDD0DF"}
    ]
  }
}
```

输出中的 `commands.jsx` 可以通过 `Illustrator.Application.DoJavaScriptFile` 执行，在新文档中重建整幅图。Python 入口同时驱动桌面的光标动画。

### 箭头轮廓与原生描边样式

每支箭头使用一个对象 ID。坐标单位为点，纵坐标向下。下面的曲线示例指定了控制柄、箭头深度和基线全宽。

```json
{
  "id": "connector",
  "kind": "arrow",
  "layer": "Connections",
  "points": [[10, 50], [105, 24]],
  "handles": [{"right": [36, 84]}, {"left": [82, 24]}],
  "stroke": "#262B75",
  "stroke_width": 4,
  "arrowheads": {"start": 0, "end": 7, "end_length": 16, "end_width": 12, "align": 0}
}
```

- 实心三角箭头默认输出一个有填色、无描边的闭合 PathItem。曲线的两条边缘保留三次贝塞尔控制柄。可在直接选择工具中编辑任一锚点，修改原中心线与杆宽也可以从场景 JSON 重新生成。
- `start`、`end` 中的 0 表示该端无箭头，7 表示实心三角形。每端支持 `*_scale` 百分比或以点为单位的 `*_length`、`*_width`。长度与宽度可单独覆盖默认尺寸。几何模式默认深度和全宽均为杆宽的 8 倍乘比例。短箭头按可用长度缩减头部，基线全宽至少为杆宽的 1.1 倍。
- `align: 0` 将箭尖放在原端点，沿端点切线向后计算基线。`align: 1` 将基线放在原端点，箭尖向外延伸。双向箭头分别处理两端。虚线的几何形式是一组可编辑路径，带平端帽的箭杆止于基线。
- `arrow_backend: "geometry"` 明确选择三角形轮廓。`"native"` 要求 Illustrator 描边面板的原生箭头，程序从随 Skill 分发的 AI 模板临时副本取得外观。模板收录终点 7、起点 0、对齐 0、起点比例 100 的八种终点比例：20、57、64.6、76、81.0667、81.4286、88.6667、91.2。76% 使用模板的 GraphicStyle.applyTo，其余比例复制具名原型。缺少指定样式时原生模式报错。
- 默认的 `"auto"` 对实心三角箭头使用闭合轮廓。其他编号或虚线优先匹配模板，匹配失败时输出几何三角头并记录警告。描边预设编号的合法范围为 0–39。几何模式只绘制三角形。
- 渲染前规划图层和组的堆叠，波次只决定对象何时出现。Python 桌面入口使用独立 COM 辅助进程，每次调用默认限时 60 秒。超时后停止该作业。单独在 Illustrator 内执行导出的 JSX 不包含外部看门狗。

普通 FigureSpec 使用相同的几何算法。其 `arrow_style.width`、`head_size`、可选的 `head_width` 分别表示杆宽、头深和基线全宽，单位均为点。

实机回归使用独立测试文档，检查六倍分辨率导出、重新打开后的锚点与方向柄，以及移去前景后的可见性。可在 Skill 根目录运行：

```powershell
$env:ILLUSTRATOR_INTEGRATION = '1'
python -m unittest discover -s tests -v
```

## 自定义图形和速度

```powershell
python examples/swarm_draw.py --source-svg "D:/artwork/figure.svg" --output-dir outputs/custom_01 --cursors 20 --duration 45 --start-delay 5
```

SVG 顶层图形和分组决定任务粒度。完整图形若只有一个顶层分组，只会有一个光标获得任务。准备展示素材时，把各区域的背景、线条、图标和完整文字块拆成合理的顶层单元，使任务数超过光标数。文字块中的多行仍保持在同一文本对象中。SVG 输入限制沿用 `progressive_svg.py`。

`--reveal-svg` 为 SVG 预载模式。Illustrator 一次导入完整矢量稿，先隐藏绘图单元，再按空间波次显示。每波只切换可见性并刷新，保留 SVG 原有的组层级和遮挡顺序。适合对象多、跨文档复制导致光标停顿的演示。

`--duration` 为各轮动画时长总和，实际过程还包含 COM 复制和刷新时间。导入、对齐和最终保存也需要额外时间。实际绘制时间写入 `process.json`。

已知画板屏幕矩形时，可以指定坐标，单位是 Windows 物理像素。

```powershell
python examples/swarm_draw.py --output-dir outputs/aligned_01 --artboard-rect 120 150 1120 620
```

坐标表示屏幕上的左边界、上边界、宽和高。窗口、显示器或缩放变化后需要重新对齐。

## 输出与执行方式

- `swarm.ai` 保存真实、可编辑的 Illustrator 图形和文字。
- `final.png` 是 Illustrator 导出的完整画板预览。
- `process.json` 记录成功、失败或取消状态、每轮对象数量及实际时长。
- `process.log` 保存 COM 调用诊断。
- `prepared.svg` 是带有稳定分组名称的中间文件。
- 基础图元模式保存 `scene.json` 和可执行的 `commands.jsx`。

多光标是同步演示动画。实际对象创建由一个 COM 工作线程分轮执行，每轮统一刷新。界面中的 cursors 数值表示动画光标数量。系统鼠标输入仍由使用者控制。最终 AI 和 PNG 包含原图内容，录屏可以捕获桌面上的光标和进度条。

成功后叠加层会在 3 秒内关闭。失败或中途取消会保留本次创建的部分文档和日志，下一次运行应指定新的输出目录。
