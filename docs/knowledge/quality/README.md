# 质量与经验库

| 问题 | 核验和修正 |
| --- | --- |
| 箭身和头部分离、尖端错位 | 核对肩点、方向及轮廓。二维检查像素及控制柄，三维检查共边、切线和背面。[二维桌面 QA](../../../tests/test_arrow_pixels.py) · [三维几何 QA](../../../tests/test_solid_geometry.py) |
| 隐藏轮廓或白线泄漏 | 核对兄弟次序、透明度和描边。隐藏前景验证底层路径，复原后比较像素。[遮挡 QA](../../occlusion.md) |
| 同场景立体角度不一致 | 检查共享相机，核对正交比例、透视缩短、近裁平面及世界光线。[投影契约](../../artwork_geometry.md) |
| 多行标签被拆开 | 读回类型、内容、行距、字体和对齐。重开 AI，删除及恢复分隔符，确认标签数量不变。[桌面回归](../../../tests/test_projected_artwork_integration.py) |
| 图形难以继续编辑 | 确认稳定 ID、父组、原生对象类型、可编辑性与路径开闭。[原生检查](../../../src/illustrator/jsx/verify_occlusion.jsx) |
