#!/usr/bin/env python3
"""画出两个 CSV 的原始波形与频谱（纵轴单位 Gauss）。

每个文件生成一张图，上下两栏：
  上：所选通道磁场随时间的原始波形（0--100 s）
  下：去均值 + Hann 窗后的单边幅度谱（0--10 Hz，对数纵轴）

用法：
    python plot_raw_spectrum.py                     # 默认只画 Ib
    python plot_raw_spectrum.py --col Ia,Ib         # 画多路
    python plot_raw_spectrum.py --col all           # 三路全画
    python plot_raw_spectrum.py --fs 500 --fmax 2 -o plots
"""

from __future__ import annotations

import argparse
from pathlib import Path

# 不强制 Agg：有显示环境时弹窗显示，无显示（SSH/无 DISPLAY）时 matplotlib
# 会自动退回 Agg，savefig 照常工作。
import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

HERE = Path(__file__).resolve().parent

# 中文标签：装了 CJK 字体就用，避免标题出现方框
_CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
              "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback",
              "SimHei", "Microsoft YaHei"]
_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = ["DejaVu Sans"] + [f for f in _CJK_FONTS if f in _installed]
plt.rcParams["axes.unicode_minus"] = False

# 分类色板（经 validate_palette.js 校验：CVD ΔE≥9.2，普通视觉 ΔE≥27.6）
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
# 通道 → 颜色固定绑定，只画其中一路时颜色不变
COLORS = {"Ia": "#2a78d6", "Ib": "#eb6834", "Id": "#1baf7a"}
TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID_COLOR = "#e4e3df"
SURFACE = "#ffffff"

FILES = ["r_with_current_f4s_fc2s.csv", "r_without_current.csv"]
TITLES = {"r_with_current_f4s_fc2s.csv": "有电流（f₄s, f_c2s）",
          "r_without_current.csv": "无电流"}


def amplitude_spectrum(x: np.ndarray, fs: float) -> tuple[np.ndarray, np.ndarray]:
    """单边幅度谱，返回 (频率 Hz, 幅度 Gauss)，按窗函数相干增益归一化。"""
    x = np.asarray(x, dtype=float)
    x = x - x.mean()
    n = x.size
    w = np.hanning(n)
    spec = np.fft.rfft(x * w)
    amp = 2.0 * np.abs(spec) / w.sum()
    amp[0] /= 2.0  # 直流与奈奎斯特不翻倍
    freq = np.fft.rfftfreq(n, d=1.0 / fs)
    return freq, amp


def style_axes(ax: plt.Axes, xlabel: str, ylabel: str) -> None:
    ax.set_xlabel(xlabel, color=TEXT_SECONDARY, fontsize=10)
    ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=10)
    ax.grid(True, color=GRID_COLOR, linewidth=0.7)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID_COLOR)
    ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)


def plot_file(path: Path, out_path: Path, fs: float, fmax: float = 10.0,
              cols: list[str] | None = None,
              dpi: int = 160) -> tuple[Path, plt.Figure, list[dict]]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    cols = [c for c in (cols or list(df.columns)) if c in df.columns]
    if not cols:
        raise ValueError(f"{path.name}: 没有列 {cols}")
    t = np.arange(len(df)) / fs
    single = len(cols) == 1

    fig, (ax_wave, ax_spec) = plt.subplots(
        2, 1, figsize=(12.5, 8.2), dpi=dpi,
        gridspec_kw={"height_ratios": [1, 1], "hspace": 0.42})

    peaks = []
    for col in cols:
        # 颜色跟着通道走，不随选中顺序变化（Ia/Ib/Id 各自固定）
        c = COLORS.get(col, SERIES_COLORS[cols.index(col) % len(SERIES_COLORS)])
        y = df[col].to_numpy(dtype=float)
        ax_wave.plot(t, y, linewidth=0.8, color=c, label=col, rasterized=True)

        f, a = amplitude_spectrum(y, fs)
        sel = (f >= 0.02) & (f <= fmax)
        # 主峰（基频）：0.05 Hz 以上幅度最大处
        k = int(np.argmax(np.where(f >= 0.05, a, 0.0)))
        peaks.append({"col": col, "f": float(f[k]), "a": float(a[k])})
        ax_spec.semilogy(f[sel], a[sel], linewidth=0.9, color=c,
                         label=f"{col}  {f[k]:.3f} Hz / {a[k]:.3f} G")

    title_prefix = f"{TITLES.get(path.name, path.stem)} — {', '.join(cols)}"
    ax_wave.set_title(f"{title_prefix} 原始波形",
                      color=TEXT_PRIMARY, fontsize=13, loc="left",
                      pad=12 if single else 26)
    if not single:
        # 单通道不放图例：标题已经点名，图例只是空占位
        ax_wave.legend(loc="lower left", bbox_to_anchor=(0, 1.0),
                       ncol=min(len(cols), 3), frameon=False, fontsize=9,
                       labelcolor=TEXT_PRIMARY, borderaxespad=0,
                       handlelength=1.6, columnspacing=1.8)
    style_axes(ax_wave, "Time (s)", "Magnetic field B (Gauss)")
    ax_wave.margins(x=0)
    ax_wave.set_xlim(0, t[-1])

    peak = peaks[0]
    f0 = float(np.mean([p["f"] for p in peaks]))
    ax_spec.set_title(
        f"幅度谱（去均值 + Hann 窗）· 基频 {f0:.3f} Hz ≈ {f0 * 60:.1f} rpm",
        color=TEXT_PRIMARY, fontsize=12, loc="left", pad=12 if single else 30)
    if not single:
        ax_spec.legend(loc="lower left", bbox_to_anchor=(0, 1.0),
                       ncol=min(len(cols), 3), frameon=False, fontsize=9,
                       labelcolor=TEXT_PRIMARY, borderaxespad=0,
                       handlelength=1.6, columnspacing=2.0)
    style_axes(ax_spec, "Frequency (Hz)", "Amplitude (Gauss)")
    ax_spec.set_xlim(0, fmax)

    # 基频参考线
    if f0 <= fmax:
        ax_spec.axvline(f0, color=TEXT_SECONDARY, linewidth=0.9,
                        linestyle=(0, (4, 3)), alpha=0.5)
        if single:
            ax_spec.annotate(f"{peak['f']:.3f} Hz\n{peak['a']:.3f} G",
                             xy=(peak["f"], peak["a"]), xytext=(9, -2),
                             textcoords="offset points", fontsize=9,
                             color=TEXT_SECONDARY, va="top")

    fig.suptitle(path.stem, color=TEXT_PRIMARY, fontsize=14, x=0.012, ha="left",
                 y=0.995)
    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.15)
    return out_path, fig, peaks


def main() -> None:
    parser = argparse.ArgumentParser(description="原始波形 + 频谱")
    parser.add_argument("files", nargs="*", default=None, help="CSV 文件")
    parser.add_argument("-o", "--out-dir", default="plots", help="输出目录")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz")
    parser.add_argument("--fmax", type=float, default=10.0, help="频谱显示上限 Hz")
    parser.add_argument("--col", default="Ib",
                        help="要画的列，逗号分隔，默认 Ib；写 all 画全部列")
    parser.add_argument("--no-show", action="store_true",
                        help="只保存图片，不弹窗显示")
    args = parser.parse_args()
    cols = None if args.col.strip().lower() == "all" else \
        [c.strip() for c in args.col.split(",") if c.strip()]

    files = [Path(f) for f in args.files] if args.files else [HERE / f for f in FILES]
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = HERE / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    tag = "all" if cols is None else "_".join(cols)
    figs = []
    for f in files:
        png, fig, peaks = plot_file(f, out_dir / f"{f.stem}_{tag}_raw_spectrum.png",
                                    args.fs, args.fmax, cols)
        print(f"[完成] {png}")
        for p in peaks:
            print(f"       {p['col']}: 主峰 {p['f']:.3f} Hz / {p['a']:.3f} G"
                  f"（{p['f'] * 60:.1f} rpm）")
        figs.append(fig)

    # 所有图都存好后统一显示；无图形界面时（Agg 后端）plt.show() 无意义，跳过
    if args.no_show:
        plt.close("all")
    elif matplotlib.get_backend().lower().startswith("agg"):
        print("[提示] 当前是 Agg 后端（无图形界面），只保存图片，不弹窗")
        plt.close("all")
    else:
        plt.show()


if __name__ == "__main__":
    main()
