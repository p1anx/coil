#!/usr/bin/env python3
"""把文件夹里所有 CSV 波形画成图并保存为 PNG。

CSV 约定：第一行是列名（如 Ia,Ib,Id），后面每行一个采样点，没有时间列。

用法：
    python plot_csv_waveforms.py                 # 当前目录
    python plot_csv_waveforms.py ./data -o ./png --fs 20000
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib

matplotlib.use("Agg")  # 无显示环境也能保存图片

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

# 中文标签兜底：装了 CJK 字体就用，避免标题/坐标轴出现方框
_CJK_FONTS = ["Noto Sans CJK SC", "Source Han Sans SC", "WenQuanYi Micro Hei",
              "WenQuanYi Zen Hei", "Droid Sans Fallback", "SimHei", "Microsoft YaHei"]
_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = ["DejaVu Sans"] + [f for f in _CJK_FONTS if f in _installed]

# 分类色板（前 3 个槽位，已通过色觉障碍区分度校验），按固定顺序使用，不循环
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a", "#eda100", "#e87ba4", "#008300", "#6250d6", "#e34948"]
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID_COLOR = "#e4e3df"


def _load_csv(path: Path) -> pd.DataFrame:
    """读取一个 CSV，只保留数值列。"""
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    # 丢掉全空/非数值列（例如某些导出文件带的索引或时间戳列）
    numeric = df.apply(pd.to_numeric, errors="coerce")
    keep = [c for c in numeric.columns if numeric[c].notna().any()]
    return numeric[keep].dropna(how="all")


def plot_csv(path: Path, out_path: Path, fs: float | None = None,
             ylabel: str | None = None, dpi: int = 150) -> Path:
    """画单个 CSV 的波形图并保存。"""
    df = _load_csv(path)
    if df.empty:
        raise ValueError(f"{path.name}: 没有可绘制的数值列")

    n = len(df)
    x = np.arange(n) / fs if fs else np.arange(n)
    x_label = "Time (s)" if fs else "Sample index"

    fig, ax = plt.subplots(figsize=(11, 4.6), dpi=dpi)
    for i, col in enumerate(df.columns):
        ax.plot(x, df[col].to_numpy(), linewidth=0.9,
                color=SERIES_COLORS[i % len(SERIES_COLORS)], label=col)

    # 3 条曲线：图例始终显示（不靠颜色区分），放在标题下方一行，避免压住波形
    ncol = min(len(df.columns), 4)
    ax.set_title(path.stem, color=TEXT_PRIMARY, fontsize=13, loc="left",
                 pad=26 if len(df.columns) > 1 else 10)
    if len(df.columns) > 1:
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=ncol,
                  frameon=False, fontsize=9, labelcolor=TEXT_PRIMARY,
                  borderaxespad=0, handlelength=1.6, columnspacing=1.8)

    ax.set_xlabel(x_label, color=TEXT_SECONDARY, fontsize=10)
    if ylabel:
        ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=10)

    ax.grid(True, color=GRID_COLOR, linewidth=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID_COLOR)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)

    ax.margins(x=0)
    fig.tight_layout()
    fig.savefig(out_path, facecolor="white", bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    return out_path


def plot_csv_folder(folder: str | Path, out_dir: str | Path | None = None,
                    fs: float | None = None, ylabel: str | None = None,
                    dpi: int = 150) -> list[Path]:
    """把 folder 里所有 CSV 画出来，保存到 out_dir（默认 <folder>/plots）。

    参数：
        folder:  CSV 所在文件夹
        out_dir: 图片输出文件夹，默认 folder/plots
        fs:      采样率 (Hz)；给出时横轴为秒，否则为采样点序号
        ylabel:  纵轴标题，如 "Current (A)"；None 表示不写
        dpi:     输出图片分辨率

    返回：成功生成的 PNG 路径列表
    """
    folder = Path(folder)
    out_dir = Path(out_dir) if out_dir else folder / "plots"
    out_dir.mkdir(parents=True, exist_ok=True)

    csv_files = sorted(p for p in folder.iterdir()
                       if p.is_file() and p.suffix.lower() == ".csv")
    if not csv_files:
        print(f"没有在 {folder} 找到 CSV 文件")
        return []

    saved: list[Path] = []
    for csv in csv_files:
        try:
            png = plot_csv(csv, out_dir / f"{csv.stem}.png", fs=fs,
                           ylabel=ylabel, dpi=dpi)
        except Exception as exc:  # 单个文件坏了不影响其它文件
            print(f"[跳过] {csv.name}: {exc}")
            continue
        print(f"[完成] {png}")
        saved.append(png)
    return saved


def main() -> None:
    parser = argparse.ArgumentParser(description="批量绘制文件夹中的 CSV 波形")
    parser.add_argument("folder", nargs="?", default=".", help="CSV 文件夹，默认当前目录")
    parser.add_argument("-o", "--out-dir", default=None, help="图片输出目录，默认 <folder>/plots")
    parser.add_argument("--fs", type=float, default=None, help="采样率 Hz，给出后横轴为秒")
    parser.add_argument("--ylabel", default=None, help='纵轴标题，如 "Current (A)"')
    parser.add_argument("--dpi", type=int, default=150, help="图片分辨率，默认 150")
    args = parser.parse_args()

    plot_csv_folder(args.folder, args.out_dir, fs=args.fs,
                    ylabel=args.ylabel, dpi=args.dpi)


if __name__ == "__main__":
    main()
