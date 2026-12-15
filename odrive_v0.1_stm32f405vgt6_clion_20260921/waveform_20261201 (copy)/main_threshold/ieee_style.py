"""IEEE 期刊图形样式：matplotlib rcParams + 保存 helper。

用法：
    from ieee_style import apply_ieee_style, ieee_figsize, save_ieee

    apply_ieee_style()
    fig, ax = plt.subplots(figsize=ieee_figsize("single", 3.2))
    ...
    save_ieee(fig, "plots/fig1")     # -> fig1.png（600 dpi）
"""

import matplotlib.pyplot as plt

IEEE_SINGLE_COL = 3.5    # in (88.9 mm)
IEEE_DOUBLE_COL = 7.16   # in (181.8 mm)
IEEE_MAX_HEIGHT = 9.0


def apply_ieee_style(base_font=9.0):
    """设置 IEEE 期刊常用的 matplotlib 样式（英文、衬线、细线、白底）。"""
    plt.rcParams.update({
        # 字体：Times 系衬线；找不到时退回 Nimbus Roman / DejaVu Serif
        "font.family": "serif",
        "font.serif": ["Times New Roman", "Nimbus Roman", "DejaVu Serif"],
        "mathtext.fontset": "stix",
        "font.size": base_font,
        "axes.labelsize": base_font,
        "axes.titlesize": base_font,
        "xtick.labelsize": base_font - 1,
        "ytick.labelsize": base_font - 1,
        "legend.fontsize": base_font - 1,

        # 坐标轴 / 刻度：细线、朝内、四边
        "axes.linewidth": 0.8,
        "axes.edgecolor": "black",
        "axes.labelcolor": "black",
        "xtick.color": "black",
        "ytick.color": "black",
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.minor.size": 1.5,
        "ytick.minor.size": 1.5,
        "xtick.major.width": 0.8,
        "ytick.major.width": 0.8,

        # 线条 / 标记 / 图例
        "lines.linewidth": 0.8,
        "lines.markersize": 3.0,
        "legend.frameon": False,

        # 网格默认关闭（需要时手动开浅色点线）
        "axes.grid": False,
        "grid.linewidth": 0.4,
        "grid.alpha": 0.35,
        "grid.linestyle": ":",

        # 白底 + 矢量字体嵌入
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "savefig.facecolor": "white",
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.02,
    })


def ieee_figsize(width="single", height=3.0):
    """返回 IEEE 栏宽对应的 figsize；width = 'single' 或 'double'。"""
    w = IEEE_SINGLE_COL if width == "single" else IEEE_DOUBLE_COL
    return (w, min(height, IEEE_MAX_HEIGHT))


def save_ieee(fig, path_no_ext, dpi=600):
    """保存 600 dpi PNG，返回 png 路径。"""
    png = path_no_ext + ".png"
    fig.savefig(png, dpi=dpi)
    return png
