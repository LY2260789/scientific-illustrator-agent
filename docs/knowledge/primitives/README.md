# 基础图元库

| 图元 | 参数和验证 |
| --- | --- |
| 二维箭头 | 路线、Bézier 控制柄、头宽和深度，实心轮廓或原生 Stroke 端点。[实现](../../../src/layout/arrow_geometry.py) · [几何回归](../../../tests/test_arrow_geometry.py) |
| 三维箭头及长方体 | 方向、姿态、尺寸、弯曲角度和共享相机，输出原生投影面。[实现](../../../src/layout/solid_geometry.py) · [几何回归](../../../tests/test_solid_geometry.py) |
| 标注和文字 | 一个语义标签使用一个 TextFrame，支持段落及整体样式。[实现](../../../src/illustrator/jsx/text_frame.jsx) · [桌面回归](../../../tests/test_projected_artwork_integration.py) |
| 基础二维形状 | 矩形、椭圆、带显式控制柄的开闭路径。[实现](../../../src/illustrator/jsx/artwork.jsx) · [实测案例](../cases/README.md) |

液滴、坐标轴及流线应随实际案例积累参数和验证方式。
