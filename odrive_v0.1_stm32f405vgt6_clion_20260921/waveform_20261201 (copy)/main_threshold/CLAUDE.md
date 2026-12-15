# CLAUDE.md — main_threshold

## 图形要求：按 IEEE 期刊格式出图

本目录所有用于论文 / 报告的图必须遵循下面的 IEEE 图形规范。
新增绘图函数时，先套 `ieee_style.py`，再检查文末清单。

### 尺寸与分辨率

- **单栏宽 3.5 in（88.9 mm）**，**双栏宽 7.16 in（181.8 mm）**；高度按内容，
  不超过 9 in。
- 线条图位图 **≥ 600 dpi**；照片 ≥ 300 dpi。
- 只输出 **PNG**；不需要 PDF/EPS。
- 白底，不使用透明背景。

### 字体与文字

- 衬线字体：**Times New Roman**（回退 Nimbus Roman / DejaVu Serif）。
- 坐标轴标签 8–10 pt，刻度 7–9 pt，图例 7–9 pt（均为最终尺寸）。
- **图内文字用英文**；单位写在括号里，例如 `Time (ms)`、`Amplitude (V)`。
- 数学符号用 mathtext（stix），例如 `$I$`、`$Q$`、`$\theta$`。

### 线条、标记与坐标轴

- 坐标轴线宽 0.8 pt；刻度朝内、四边都有；曲线线宽 0.6–1.0 pt。
- 标记 3–5 pt；不同曲线用**线型或标记**区分，保证转灰度后仍可分辨。
- 网格默认**关闭**；需要时用浅色点线（0.4 pt，alpha ≤ 0.35）。
- 图例无边框，放在不遮挡数据的位置。
- 颜色对色盲友好（推荐 Okabe–Ito 配色），并检查灰度可辨性。

### 图内内容

- **图内不放标题**；图题写在正文 caption，格式 `Fig. 1. ...`（IEEE 用 `Fig.`，
  不用 `Figure`）。
- 多子图用 `(a)`、`(b)` 标注（8 pt 粗体），放在子图左上角。
- 坐标范围贴合数据，不要用截断坐标轴误导读者。

### 实现方式

```python
from ieee_style import apply_ieee_style, ieee_figsize, save_ieee

apply_ieee_style()
fig, ax = plt.subplots(figsize=ieee_figsize("single", 3.2))
...
save_ieee(fig, "plots/fig1")   # 输出 plots/fig1.png（600 dpi）
```

### 出图检查清单

- [ ] 宽度 3.5 / 7.16 in，PNG ≥ 600 dpi
- [ ] 英文标签 + 单位，衬线字体 8–10 pt
- [ ] 图内无标题，图例无边框
- [ ] 灰度下仍能区分不同曲线
- [ ] 坐标范围合理，未截断
## 数据和图要求
- 原始数据和绘图保存路径要分离，不能放在一起。如果生成新的csv数据，也要分开放数据。
