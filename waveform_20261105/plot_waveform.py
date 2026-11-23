"""波形绘制工具：读取 CSV，把每一列画成一条曲线。"""

import numpy as np
import pandas as pd
import matplotlib.pyplot as plt
from matplotlib import font_manager

# 中文字体：从候选里挑第一个系统已安装的，避免中文显示成方框
_CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei",
    "SimHei", "Droid Sans Fallback",
]
_available = {f.name for f in font_manager.fontManager.ttflist}
_cjk = [f for f in _CJK_CANDIDATES if f in _available]
if _cjk:
    # CJK 字体放最前（这些字体本身也带拉丁字形），DejaVu 作最后兜底
    plt.rcParams["font.sans-serif"] = _cjk + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False  # 负号正常显示

# 分类配色（固定顺序分配，不循环使用）
SERIES_COLORS = [
    "#2a78d6",  # 蓝
    "#eb6834",  # 橙
    "#1baf7a",  # 青绿
    "#eda100",  # 黄
    "#e87ba4",  # 品红
    "#008300",  # 绿
    "#6250d6",  # 紫
    "#e34948",  # 红
]

INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
SURFACE = "#fcfcfb"
GRID = "#d9d8d4"


def plot_waveform(
    csv_path,
    fs=1.0,
    columns=None,
    start=0.0,
    end=None,
    show_mean=False,
    unit="G",
    title=None,
    xlabel=None,
    save_path=None,
    dpi=150,
    show=True,
):
    """绘制 CSV 中各列的波形。

    Parameters
    ----------
    csv_path : str
        CSV 文件路径，第一行为列名。
    fs : float, optional
        采样率 (Hz)。为 1 时横轴即采样点序号；给定采样率则换算为秒。
    columns : list[str] | None
        要绘制的列名，默认绘制全部列。
    start, end : float
        横轴起止范围（单位与横轴一致，默认按采样点序号）。
    show_mean : bool
        是否画出每条波形的均值虚线，便于观察直流偏置。
    unit : str | None
        纵轴单位，默认 "G"（高斯）。传 None 则纵轴只写列名。
    title : str, optional
        图标题。
    xlabel : str, optional
        横轴标签，默认按 fs 自动生成。
    save_path : str, optional
        保存路径；给定时保存图片。
    dpi : int
        保存图片的分辨率。
    show : bool
        是否调用 plt.show() 显示窗口。

    Returns
    -------
    fig, axes : matplotlib Figure 与 Axes 数组
    """
    df = pd.read_csv(csv_path)

    if columns is None:
        columns = list(df.columns)
    missing = [c for c in columns if c not in df.columns]
    if missing:
        raise KeyError(f"CSV 中不存在这些列: {missing}；可用列: {list(df.columns)}")

    # 横轴：采样点序号或秒
    if fs and fs != 1.0:
        x = np.arange(len(df)) / float(fs)
        default_xlabel = "时间 (s)"
    else:
        x = np.arange(len(df))
        default_xlabel = "采样点"

    # 裁剪显示区间
    mask = np.ones(len(x), dtype=bool)
    if start:
        mask &= x >= start
    if end is not None:
        mask &= x <= end
    if not mask.any():
        raise ValueError("start/end 区间内没有数据，请检查范围。")

    n = len(columns)
    # 每列一个子图，共用横轴；单列时只有一张图
    fig, axes = plt.subplots(
        n, 1, figsize=(10, 2.2 * n), sharex=True, squeeze=False, facecolor=SURFACE
    )
    axes = axes[:, 0]

    for i, (ax, col) in enumerate(zip(axes, columns)):
        y = df[col].to_numpy()[mask]
        color = SERIES_COLORS[i % len(SERIES_COLORS)]

        ax.plot(x[mask], y, color=color, linewidth=1.0, label=col)

        if show_mean:
            mean = float(np.mean(y))
            ax.axhline(
                mean, color=INK_SECONDARY, linewidth=1.0,
                linestyle="--", alpha=0.8, label=f"均值 {mean:.4f}",
            )

        ax.set_facecolor(SURFACE)
        ax.set_ylabel(f"{col} ({unit})" if unit else col, color=INK_SECONDARY)
        ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
        ax.tick_params(colors=INK_SECONDARY, labelsize=9)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)

        # 纵轴标签已标明是哪一列，单条曲线不需要图例；只有均值线时才需要
        if show_mean:
            ax.legend(loc="upper right", frameon=False, fontsize=9,
                      labelcolor=INK_PRIMARY)

    axes[-1].set_xlabel(xlabel or default_xlabel, color=INK_SECONDARY)

    if title:
        fig.suptitle(title, color=INK_PRIMARY, fontsize=12)
        fig.tight_layout()
    else:
        fig.tight_layout()

    if save_path:
        fig.savefig(save_path, dpi=dpi, facecolor=SURFACE, bbox_inches="tight")
        print(f"已保存图片: {save_path}")

    if show:
        plt.show()

    return fig, axes


if __name__ == "__main__":
    plot_waveform(
        "coil_magnetic.csv",
        fs=500,
        show_mean=True,
        title="线圈磁场波形（Gauss）",
        save_path="coil_magnetic.png",
        show=True,
    )
