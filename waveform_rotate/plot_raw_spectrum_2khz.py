#!/usr/bin/env python3
"""按 2 kHz 采样率重画 CSVs 的原始波形与频谱（纵轴单位 Gauss）。

与 plot_raw_spectrum.py 的区别：
  1. 采样率默认 2000 Hz（原来 500 Hz），时长 = 点数 / fs；
  2. 图上不加任何 title，只保留坐标轴标签；
  3. 图片输出到 plots_2kHz/。

每个文件一张图，上下两栏：
  上：所选通道随时间的原始波形
  下：去均值 + Hann 窗后的单边幅度谱（对数纵轴）

用法：
    python plot_raw_spectrum_2khz.py                  # 默认只画 Ib，频谱 0--100 Hz
    python plot_raw_spectrum_2khz.py --col all        # 三路全画
    python plot_raw_spectrum_2khz.py --fmax 1000      # 看到奈奎斯特（1 kHz）
    python plot_raw_spectrum_2khz.py --no-show
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

HERE = Path(__file__).resolve().parent

# 中文标签：装了 CJK 字体就用，避免文字出现方框
_CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
              "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback",
              "SimHei", "Microsoft YaHei"]
_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = ["DejaVu Sans"] + [f for f in _CJK_FONTS if f in _installed]
plt.rcParams["axes.unicode_minus"] = False

FS = 2000.0          # 采样率 (Hz)
OUT_DIR = "plots_2kHz"
FILES = ["r_with_current_f4s_fc2s.csv", "r_without_current.csv"]

# 分类色板（经 validate_palette.js 校验：CVD ΔE≥9.2，普通视觉 ΔE≥27.6）
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
# 通道 → 颜色固定绑定，只画其中一路时颜色不变
COLORS = {"Ia": "#2a78d6", "Ib": "#eb6834", "Id": "#1baf7a"}

TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID_COLOR = "#e4e3df"
SURFACE = "#ffffff"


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


def plot_file(path: Path, out_path: Path, fs: float, fmax: float = 100.0,
              cols: list[str] | None = None,
              dpi: int = 160) -> tuple[Path, plt.Figure, list[dict]]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    cols = [c for c in (cols or list(df.columns)) if c in df.columns]
    if not cols:
        raise ValueError(f"{path.name}: 找不到要画的列 {cols}")
    t = np.arange(len(df)) / fs
    single = len(cols) == 1

    fig, (ax_wave, ax_spec) = plt.subplots(
        2, 1, figsize=(12.5, 7.6), dpi=dpi,
        gridspec_kw={"height_ratios": [1, 1], "hspace": 0.45})

    peaks = []
    for col in cols:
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

    # 标题一律不写：单通道靠纵轴标签点名，多通道靠图例
    ylab = (f"{cols[0]} magnetic field B (Gauss)" if single
            else "Magnetic field B (Gauss)")
    if not single:
        ax_spec.legend(loc="lower left", bbox_to_anchor=(0, 1.0),
                       ncol=min(len(cols), 3), frameon=False, fontsize=9,
                       labelcolor=TEXT_PRIMARY, borderaxespad=0,
                       handlelength=1.6, columnspacing=2.0)
    style_axes(ax_wave, "Time (s)", ylab)
    ax_wave.margins(x=0)
    ax_wave.set_xlim(0, t[-1])

    style_axes(ax_spec, "Frequency (Hz)", "Amplitude (Gauss)")
    ax_spec.set_xlim(0, fmax)

    # 基频参考线；单通道时把峰值直接标在峰旁边
    f0 = float(np.mean([p["f"] for p in peaks]))
    if f0 <= fmax:
        ax_spec.axvline(f0, color=TEXT_SECONDARY, linewidth=0.9,
                        linestyle=(0, (4, 3)), alpha=0.5)
        if single:
            p = peaks[0]
            ax_spec.annotate(f"{p['f']:.3f} Hz\n{p['a']:.3f} G\n{p['f'] * 60:.1f} rpm",
                             xy=(p["f"], p["a"]), xytext=(9, -2),
                             textcoords="offset points", fontsize=9,
                             color=TEXT_SECONDARY, va="top")

    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.15)
    return out_path, fig, peaks


def main() -> None:
    parser = argparse.ArgumentParser(description="2 kHz 采样率下的原始波形 + 频谱")
    parser.add_argument("files", nargs="*", default=None, help="CSV 文件")
    parser.add_argument("-o", "--out-dir", default=OUT_DIR, help="输出目录")
    parser.add_argument("--fs", type=float, default=FS, help=f"采样率 Hz，默认 {FS:g}")
    parser.add_argument("--fmax", type=float, default=100.0,
                        help="频谱显示上限 Hz，默认 100（可给 1000 看全带宽）")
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
        png, fig, peaks = plot_file(f, out_dir / f"{f.stem}_{tag}_fs{args.fs:g}.png",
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
