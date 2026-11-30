# Scientific Illustrator Agent 能力审计

审计日期为 2026-11-29，目标版本为 0.4.0。工作区起点为 `fa7280a7b0fddeec3a2a2abd6cbe734d80b5b6f5` 加既有未提交改动，远端发布基线为 `beaa32d2ab7d47dc99cf6bdd37537c386478e07d`。工作区开始时已有多项本地开发成果。审计现场保留了 79 个文件的 SHA-256 和 Git 状态，记录在本地 `outputs/skill_audit_v040/baseline.json`。

## 审计范围与执行路径

| 范围 | 审计结论 |
| --- | --- |
| 技能入口和发布物 | 根目录 SKILL.md、README、Python 项目配置及两个本机安装副本；审计开始时三个 SKILL.md 的 SHA-256 一致 |
| FigureSpec | `render_spec.py` → Pydantic 校验 → 自动/参考布局 → JSX → COM → AI/PNG/原生对象清单 |
| Artwork | `render_artwork.py`、`swarm_draw.py` 和 `draw_scene_with_pen.py` → 空间编译 → 预分配堆叠槽位 → 原生绘制与验证 |
| SVG | `progressive_svg.py` 与 SVG 多鼠标入口验证支持的 SVG 子集，临时导入、整理文字并复制到新文档 |
| 桌面执行 | `com_client.py` 管理文档所有权，`guarded_client.py` 管理子进程超时和连接故障。已有 Illustrator 26.3.1 历史验收 |
| 案例与测试 | 核对公开 SOC、投影棱柱、PM2.5、SVG/多鼠标样例，以及工作区的峡湾案例记录。本 Fork 的基线 unittest 为 84 通过、8 项桌面用例跳过（Windows 与 macOS 离线矩阵）。默认 pytest 原先误收集 `demos/` 下的旧副本 |
| 平台 | 本 Fork 起，执行路径为 Windows COM 与 macOS AppleScript 双平台，由 `sys.platform` 动态选择，并动态发现已安装的 Illustrator 版本（不再依赖固定的版本名或本地化名称）。macOS 上多光标叠加层仍仅限 Windows，macOS 以无界面方式完成同样的可编辑绘制。本次审计在 Windows 与 macOS 上分别记录 |

状态口径为 **COMPLETE**（实现并通过单独验收）、**PARTIAL**（已有实现且有尚未覆盖的关键需求）、**MISSING**（无实现）、**UNVERIFIED**（存在相关实现，尚缺实际验证）。文档规则、历史截图与单一案例脚本不能独立证明通用功能完成。

## 四项能力

| 能力 | 改动前 | 0.4.0 | 实现位置、复用与证据 |
| --- | --- | --- | --- |
| 三维箭头 | **MISSING** | **PARTIAL** | 原 `layout/arrow_geometry.py` 与 `jsx/arrow_path.jsx` 是已复用的二维轮廓构造，支持曲线和可调端点，峡湾脚本手工拼装投影几何。新增 `layout/solid_geometry.py`，支持统一拓扑的直箭头和任意姿态的平面圆弧箭头，正交/透视及共享光照，可见面是 Illustrator 原生路径。离线检查拓扑、旋转、左右转向、切线和自遮挡次序。直箭头和弧形箭头各有桌面样例。最小后续改进为引入真实案例驱动的非共面扫掠及原生边界表示 |
| 遮挡与空间层级 | **PARTIAL** | **PARTIAL** | `layout/occlusion.py`、`jsx/verify_occlusion.jsx`、`renderer/reference_checks.py` 已支持分组约束、完全/局部挡住、直线补全和像素 probes。SVG 能导入剪切路径，任意 Artwork 剪切和三维交叉裁剪仍缺。新增实体 ID 解析和实体内深度排序，按组放置完整路径。跨案例可复用人工确认的整体先后关系。棱柱和三维用例通过原生对象读回、隐藏复原及像素检查。最小后续改进是增加可编辑剪切组，处理必须反转次序的局部遮挡 |
| 几何结构和空间构建 | **PARTIAL** | **PARTIAL** | 原 `layout/base.py` 与 `jsx/artwork.jsx` 支持二维图元和路径；以往投影形状为案例手工计算。现有模型空间、局部轴和投影，支持平移、旋转、尺寸调整以及圆弧转向镜像，提供闭合挤出拓扑和共享视角。离线算例覆盖等比正交、透视缩短、近裁平面以及方向。窗口内以两类投影渲染。任意镜像矩阵、平滑曲面、组合几何布尔操作与多对象深度求解待支持。最小后续改进是从一个成熟科研案例提取可复用的组合对象和部件约束 |
| 原生文本和语义结构 | **PARTIAL** | **COMPLETE（原生 FigureSpec / Artwork 标签契约）** | 两种入口复用 `jsx/text_frame.jsx`，统一换行、字体、字号、行距和段落对齐。Artwork 新增预检和类型、可编辑性、内容核验。原有 SVG `svg_label_blocks.py`、`combine_svg_labels.jsx` 继续支持显式等距 tspan，复杂 SVG 富文本为 **PARTIAL**。原生样例保留两个独立标签，桌面用例验证 AI 重开后在同一故事删除换行、恢复换行并追加文字。后续优先覆盖复杂 SVG 标签与更广的字体样例 |

三维数据由原始场景保存。Illustrator 交付物保留可编辑的二维投影面。组内排序处理自身遮挡，跨对象排序以场景声明为准。通用交替遮挡、布尔相交与任意空间曲线目前为 **MISSING**。Illustrator 2020 和其他系统的桌面兼容性为 **UNVERIFIED**。

## 本轮文件清单

- 标准与版本。 `SKILL.md`、`README.md`、`pyproject.toml`。
- 3D 几何与堆叠。 `src/layout/solid_geometry.py`、`src/layout/occlusion.py`。
- 原生文字与校验。 `src/illustrator/jsx/text_frame.jsx`、`src/illustrator/jsx/artwork.jsx`、`src/illustrator/jsx/render_scene.jsx`、`src/illustrator/jsx_builder.py`、`src/renderer/illustrator_renderer.py`、`examples/swarm_primitives.py`。
- 样例与测试。 `examples/specs/projected_solids.json`、`examples/specs/projected_curved_arrow.json`、`tests/test_solid_geometry.py`、`tests/test_projected_artwork_integration.py`、`tests/test_arrow_pixels.py`。
- 项目文档。 `docs/capability_audit.md`、`docs/artwork_geometry.md`、`docs/occlusion.md`、`docs/design_architecture.md`、`docs/knowledge/` 的总索引与六个子库索引。

远端发布还包含构成本地版本运行依赖的通用代码、测试和公开夹具。工作区案例数据、测试产物、运行日志和桌面安装副本留在本机。可在远端提交的文件清单核对发布范围。

## 可重复验证

两次验证均使用 Windows、Python 3.9.13 和 Illustrator 26.3.1。

| 阶段 | 结果 | 新增验证 |
| --- | --- | --- |
| 初次能力审计 | 62 项通过，含 56 项离线用例、6 项 Illustrator 实机用例 | 棱柱遮挡、三维路径、原生箭头、渐变与保存重开后的跨行文字 |
| v0.4.0 正式发布 | 63 项通过，含 56 项离线用例、7 项 Illustrator 实机用例 | 新增 PM2.5 FigureSpec 连续新建三个文档的回归，检查原生文字字号、字体和数量 |

两种三维样例均由 Illustrator 输出 AI/PNG。直箭头的遮挡前后用像素比较和原生锚点读回验证，弧形箭头从带倾角的透视机位查看。正式发布还通过了四光标 Artwork 冒烟检查。[v0.4.0 发布记录](https://github.com/LY2260789/scientific-illustrator-agent/releases/tag/v0.4.0)

```powershell
python -m pytest -q
python -m compileall -q src examples tests
python examples/render_artwork.py examples/specs/projected_solids.json --validate-only
python examples/render_artwork.py examples/specs/projected_curved_arrow.json --validate-only
$env:ILLUSTRATOR_INTEGRATION = '1'
python -m unittest discover -s tests -v
```

Windows 离线回归由 GitHub Actions 执行。打 Tag 前，按发布检查流程在 Windows Illustrator 实机上运行桌面套件和四光标冒烟检查，记录实际结果。[Illustrator 发布检查](../README.md#illustrator-release-checks)

下一阶段以非共面箭头与局部遮挡为两个用例，建立几何和原生可编辑性验收后再进入 Scene Graph 接口。见 [七层架构和 P0–P4 路线](design_architecture.md)。
