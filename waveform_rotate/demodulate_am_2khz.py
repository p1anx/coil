#!/usr/bin/env python3
"""AM 解调：从载波信号里取包络，绘制解调后的波形（采样率按 2 kHz）。

做法：
  1. 去均值后自动找载波：Welch 谱在 0.1--50 Hz 内最强的峰；
  2. 以载波为中心做 ±40% 带通（4 阶 Butterworth，零相位滤波），
     滤掉其余谐波/尖峰和宽带噪声；
  3. Hilbert 变换取解析信号，幅度 |z(t)| 就是包络（解调结果）；
  4. 再对包络去均值求谱，得到调制频率 f_m。

每个文件一张图，三栏：
  上：原始波形（灰）＋上下包络（橙）
  中：解调后的包络波形（去均值）
  下：包络的幅度谱（0--fmax，对数纵轴）

用法：
    python demodulate_am_2khz.py                 # Ib，fs=2 kHz
    python demodulate_am_2khz.py --col Ia,Ib     # 多路
    python demodulate_am_2khz.py --fmax 2 --no-show
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from scipy import signal

HERE = Path(__file__).resolve().parent

# 中文标签：装了 CJK 字体就用，避免文字出现方框
_CJK_FONTS = ["Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
              "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Droid Sans Fallback",
              "SimHei", "Microsoft YaHei"]
_installed = {f.name for f in font_manager.fontManager.ttflist}
plt.rcParams["font.family"] = ["DejaVu Sans"] + [f for f in _CJK_FONTS if f in _installed]
plt.rcParams["axes.unicode_minus"] = False

FS = 2000.0
OUT_DIR = "plots_2kHz_demod"
FILES = ["r_with_current_f4s_fc2s.csv", "r_without_current.csv"]

# 通道 → 颜色固定绑定；包络沿用该通道的色相，原始波形用中性灰
COLORS = {"Ia": "#2a78d6", "Ib": "#eb6834", "Id": "#1baf7a"}
SERIES_COLORS = ["#2a78d6", "#eb6834", "#1baf7a"]
RAW_COLOR = "#a8a6a1"

TEXT_PRIMARY = "#0b0b0b"
TEXT_SECONDARY = "#52514e"
GRID_COLOR = "#e4e3df"
SURFACE = "#ffffff"


def amplitude_spectrum(x: np.ndarray, fs: float,
                       pad: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """单边幅度谱，返回 (频率 Hz, 幅度)，按窗函数相干增益归一化。

    pad>1 时补零到 pad 倍长度：分辨率仍由窗长决定，只是把谱线插值得更细，
    峰值位置的读数和图上的尖峰都更准。
    """
    x = np.asarray(x, dtype=float)
    x = x - x.mean()
    n = x.size
    w = np.hanning(n)
    spec = np.fft.rfft(x * w, n=n * pad)
    amp = 2.0 * np.abs(spec) / w.sum()
    amp[0] /= 2.0
    return np.fft.rfftfreq(n * pad, d=1.0 / fs), amp


def detect_carrier(x: np.ndarray, fs: float, fmin: float = 0.1,
                   fmax: float = 50.0) -> float:
    """在 fmin--fmax 内找最强谱线作为载波频率。"""
    f, p = signal.welch(x - x.mean(), fs, nperseg=min(8192, x.size))
    m = (f >= fmin) & (f <= fmax)
    return float(f[m][np.argmax(p[m])])


def demodulate(x: np.ndarray, fs: float, fc: float,
               band: tuple[float, float] = (0.35, 1.75)
               ) -> tuple[np.ndarray, np.ndarray]:
    """带通 + Hilbert，返回 (包络, 带通后的载波信号)。

    band 是相对载波的上下截止倍数，默认 (0.35, 1.75) * fc：把 AM 的一阶边带
    （fc ± f_m）都包进来，同时挡掉 2fc 等不相干分量。带太窄会只剩载波，
    解出来的包络就几乎是常数。
    """
    lo = max(fc * band[0], 0.02)
    hi = min(fc * band[1], fs / 2 * 0.95)
    sos = signal.butter(4, [lo, hi], btype="band", fs=fs, output="sos")
    xb = signal.sosfiltfilt(sos, x - x.mean())
    return np.abs(signal.hilbert(xb)), xb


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


def plot_file(path: Path, out_path: Path, fs: float, fmax: float = 3.0,
              cols: list[str] | None = None,
              band: tuple[float, float] = (0.35, 1.75),
              dpi: int = 160) -> tuple[Path, plt.Figure, list[dict]]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    cols = [c for c in (cols or list(df.columns)) if c in df.columns]
    if not cols:
        raise ValueError(f"{path.name}: 找不到要画的列")
    t = np.arange(len(df)) / fs
    single = len(cols) == 1

    fig, (ax_raw, ax_env, ax_spec) = plt.subplots(
        3, 1, figsize=(12.5, 10.6), dpi=dpi,
        gridspec_kw={"height_ratios": [1.25, 1, 1], "hspace": 0.45})

    # 零相位滤波在两端各有约 1 s 的瞬态，画图和求谱都把两端丢掉
    trim = min(int(2.0 * fs), len(df) // 10)
    keep = slice(trim, len(df) - trim)

    results = []
    for col in cols:
        c = COLORS.get(col, SERIES_COLORS[cols.index(col) % len(SERIES_COLORS)])
        x = df[col].to_numpy(dtype=float)
        fc = detect_carrier(x, fs)
        env, _ = demodulate(x, fs, fc, band)

        # 去均值后再画，包络才能和载波画在同一零点上；两端滤波瞬态屏蔽
        xc = x - x.mean()
        env_show = env.copy()
        env_show[:trim] = np.nan
        env_show[len(df) - trim:] = np.nan
        ax_raw.plot(t, xc, linewidth=0.6, color=RAW_COLOR, alpha=0.85,
                    rasterized=True, label=f"{col} raw (mean removed)")
        ax_raw.plot(t, env_show, linewidth=1.0, color=c, label=f"{col} envelope")
        ax_raw.plot(t, -env_show, linewidth=1.0, color=c)

        env_ac = env - env.mean()
        ax_env.plot(t[keep], env_ac[keep], linewidth=1.0, color=c, label=col)

        f, a = amplitude_spectrum(env_ac[keep], fs, pad=4)
        sel = (f >= 0.02) & (f <= fmax)
        # 峰值搜索下限：Hann 窗主瓣宽约 4/T，更低的谱线只是直流漂移的泄漏
        fmin_peak = max(0.05, 4.0 * fs / env_ac[keep].size)
        # 只认“相对周围高出 3 倍以上”的真峰，避免把 1/f 肩部当成调制
        idx, _ = signal.find_peaks(np.log10(np.maximum(a, 1e-20)), prominence=0.5)
        cand = idx[(f[idx] >= fmin_peak) & (f[idx] <= fmax)]
        # 调制深度低于 2% 的谱线当噪声，不算调制
        cand = cand[a[cand] >= 0.02 * env.mean()]
        if cand.size:
            k = int(cand[np.argmax(a[cand])])
            fm, am = float(f[k]), float(a[k])
            label = f"{col}  f_m {fm:.3f} Hz / {am:.3f} G"
        else:  # 没有可辨的调制峰
            fm = am = None
            label = f"{col}  （无可辨调制峰）"
        ax_spec.semilogy(f[sel], a[sel], linewidth=0.9, color=c, label=label)

        lo, hi = np.percentile(env[keep], [0.5, 99.5])
        env_mean = float(env.mean())
        results.append({"col": col, "fc": fc, "fm": fm, "am": am,
                        "env_mean": env_mean, "env_lo": float(lo),
                        "env_hi": float(hi),
                        # AM 调制深度 m = 包络中 f_m 谱线幅度 / 包络均值
                        "m": (am / env_mean) if (am and env_mean) else 0.0})

    # 三栏都不加 title，靠坐标轴标签和图例说明内容
    lo_y, hi_y = ax_raw.get_ylim()          # 顶部留出图例的位置
    ax_raw.set_ylim(lo_y * 1.06, hi_y * 1.30)
    ax_raw.legend(loc="upper right", ncol=min(2 * len(cols), 4), frameon=False,
                  fontsize=9, labelcolor=TEXT_PRIMARY, handlelength=1.6,
                  columnspacing=1.8)
    style_axes(ax_raw, "Time (s)", "B, raw (grey) & envelope (Gauss)")
    ax_raw.margins(x=0)
    ax_raw.set_xlim(0, t[-1])

    if not single:
        ax_env.legend(loc="upper right", ncol=min(len(cols), 3), frameon=False,
                      fontsize=9, labelcolor=TEXT_PRIMARY, handlelength=1.6)
    style_axes(ax_env, "Time (s)", "Envelope − mean (Gauss)")
    ax_env.axhline(0, color=TEXT_SECONDARY, linewidth=0.8, alpha=0.4)
    ax_env.margins(x=0)
    ax_env.set_xlim(0, t[-1])

    if not single:
        ax_spec.legend(loc="upper right", ncol=min(len(cols), 3), frameon=False,
                       fontsize=9, labelcolor=TEXT_PRIMARY, handlelength=1.6)
    style_axes(ax_spec, "Frequency (Hz)", "Envelope amplitude (Gauss)")
    ax_spec.set_xlim(0, fmax)

    fms = [r["fm"] for r in results if r["fm"]]
    if fms and np.mean(fms) <= fmax:
        ax_spec.axvline(float(np.mean(fms)), color=TEXT_SECONDARY, linewidth=0.9,
                        linestyle=(0, (4, 3)), alpha=0.5)
        r = results[0]
        if single and r["fm"]:
            ax_spec.annotate(f"f_m {r['fm']:.3f} Hz\n{r['am']:.3f} G\n"
                             f"{r['fm'] * 60:.1f} rpm",
                             xy=(r["fm"], r["am"]), xytext=(9, -2),
                             textcoords="offset points", fontsize=9,
                             color=TEXT_SECONDARY, va="top")

    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.15)
    return out_path, fig, results


def main() -> None:
    parser = argparse.ArgumentParser(description="AM 解调 + 波形/包络/包络谱")
    parser.add_argument("files", nargs="*", default=None, help="CSV 文件")
    parser.add_argument("-o", "--out-dir", default=OUT_DIR, help="输出目录")
    parser.add_argument("--fs", type=float, default=FS, help=f"采样率 Hz，默认 {FS:g}")
    parser.add_argument("--fmax", type=float, default=3.0,
                        help="包络谱显示上限 Hz，默认 3")
    parser.add_argument("--col", default="Ib",
                        help="要画的列，逗号分隔，默认 Ib；写 all 画全部列")
    parser.add_argument("--band", default="0.35,1.75",
                        help="解调带通相对载波的倍数，默认 0.35,1.75")
    parser.add_argument("--no-show", action="store_true",
                        help="只保存图片，不弹窗显示")
    args = parser.parse_args()
    band = tuple(float(v) for v in args.band.split(","))[:2]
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
        png, fig, res = plot_file(f, out_dir / f"{f.stem}_{tag}_demod_fs{args.fs:g}.png",
                                  args.fs, args.fmax, cols, band)
        print(f"[完成] {png}")
        for r in res:
            mod = (f"调制 {r['fm']:.3f} Hz（{r['fm'] * 60:.1f} rpm）"
                   f" | 调制深度 {r['m'] * 100:.1f}%"
                   if r["fm"] else "无可辨调制峰")
            print(f"       {r['col']}: 载波 {r['fc']:.3f} Hz | {mod}"
                  f" | 包络 {r['env_lo']:.3f}–{r['env_hi']:.3f} G")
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
