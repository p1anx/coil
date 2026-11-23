#!/usr/bin/env python3
"""把 AM 解调出的包络整形成方波，和原始波形画在一起（采样率按 2 kHz）。

做法（复用 demodulate_am_2khz 的载波检测与 Hilbert 解调）：
  1. 带通 + Hilbert 取包络；
  2. 用包络的高低电平取中值作门限，把包络二值化成高/低两态；
  3. 中值滤波去掉抖动毛刺（默认 50 ms 窗），再按两态的中位电平还原成方波；
  4. 统计高/低电平、占空比、周期。

每个文件一张图，两栏（都不加 title）：
  上：原始波形（灰）＋方波包络上下沿（橙）
  下：方波包络本身，并画出高/低电平线

用法：
    python plot_square_envelope_2khz.py
    python plot_square_envelope_2khz.py --col Ia,Ib --smooth 0.1
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from scipy import signal

from demodulate_am_2khz import (COLORS, FS, GRID_COLOR, SERIES_COLORS,
                                SURFACE, TEXT_PRIMARY, TEXT_SECONDARY,
                                detect_carrier, demodulate, style_axes)

HERE = Path(__file__).resolve().parent

OUT_DIR = "plots_2kHz_square"
FILES = ["r_with_current_f4s_fc2s.csv", "r_without_current.csv"]
RAW_COLOR = "#a8a6a1"


def square_envelope(env: np.ndarray, fs: float,
                    smooth: float = 0.05) -> tuple[np.ndarray, np.ndarray, dict]:
    """把包络整形成两电平方波，返回 (方波, 高/低状态, 统计量)。"""
    hi = float(np.percentile(env, 90))
    lo = float(np.percentile(env, 10))
    if (hi - lo) <= 0:
        state = np.ones(env.size, dtype=bool)
    else:
        state = env > (hi + lo) / 2
    # 中值滤波去掉门限附近的毛刺（窗长取奇数个采样点）
    w = max(3, int(round(smooth * fs)) | 1)
    if w < state.size:
        state = signal.medfilt(state.astype(float), w) > 0.5

    hi_lvl = float(np.median(env[state])) if state.any() else hi
    lo_lvl = float(np.median(env[~state])) if (~state).any() else lo
    sq = np.where(state, hi_lvl, lo_lvl)

    # 统计：上升沿间隔、占空比
    edges = np.flatnonzero(np.diff(state.astype(int)) != 0)
    duty = float(state.mean())
    if edges.size >= 3:
        gaps = np.diff(edges) / fs
        period = float(np.median(gaps) * 2)   # 一个完整周期 = 两个平台
        n_cycles = int(len(gaps) // 2)
    else:
        period = float("nan")
        n_cycles = 0
    return sq, state, {"hi": hi_lvl, "lo": lo_lvl, "duty": duty,
                       "period": period, "cycles": n_cycles,
                       "depth": (hi_lvl - lo_lvl) / (hi_lvl + lo_lvl)
                       if hi_lvl + lo_lvl else 0.0}


def plot_file(path: Path, out_path: Path, fs: float,
              cols: list[str] | None = None,
              band: tuple[float, float] = (0.35, 1.75),
              smooth: float = 0.05,
              dpi: int = 160) -> tuple[Path, plt.Figure, list[dict]]:
    df = pd.read_csv(path, encoding="utf-8-sig")
    df.columns = [str(c).strip() for c in df.columns]
    cols = [c for c in (cols or list(df.columns)) if c in df.columns]
    if not cols:
        raise ValueError(f"{path.name}: 找不到要画的列")
    t = np.arange(len(df)) / fs
    trim = min(int(2.0 * fs), len(df) // 10)     # 去掉滤波两端瞬态

    fig, (ax_raw, ax_sq) = plt.subplots(
        2, 1, figsize=(12.5, 7.8), dpi=dpi,
        gridspec_kw={"height_ratios": [1.3, 1], "hspace": 0.42})

    results = []
    for col in cols:
        c = COLORS.get(col, SERIES_COLORS[cols.index(col) % len(SERIES_COLORS)])
        x = df[col].to_numpy(dtype=float)
        fc = detect_carrier(x, fs)
        env, _ = demodulate(x, fs, fc, band)
        sq, state, st = square_envelope(env, fs, smooth)
        # 包络几乎不动时，整形出来的"方波"只是噪声翻跳，直接画平线
        flat = st["depth"] < 0.02
        if flat:
            sq = np.full_like(env, env.mean())

        # 两端瞬态置 NaN，避免画出假的边沿
        sq_show = sq.copy()
        sq_show[:trim] = np.nan
        sq_show[len(df) - trim:] = np.nan

        ax_raw.plot(t, x - x.mean(), linewidth=0.6, color=RAW_COLOR, alpha=0.85,
                    rasterized=True, label=f"{col} raw (mean removed)")
        ax_raw.plot(t, sq_show, linewidth=1.1, color=c,
                    label=f"{col} square envelope")
        ax_raw.plot(t, -sq_show, linewidth=1.1, color=c)

        ax_sq.plot(t, sq_show, linewidth=1.2, color=c, label=col)
        ax_sq.axhline(st["hi"], color=TEXT_SECONDARY, linewidth=0.8,
                      linestyle=(0, (4, 3)), alpha=0.5)
        ax_sq.axhline(st["lo"], color=TEXT_SECONDARY, linewidth=0.8,
                      linestyle=(0, (4, 3)), alpha=0.5)

        results.append({"col": col, "fc": fc, "hi": st["hi"], "lo": st["lo"],
                        "p2p": st["hi"] - st["lo"],
                        "duty": st["duty"], "period": st["period"],
                        "cycles": st["cycles"], "depth": st["depth"],
                        "flat": flat})

    lo_y, hi_y = ax_raw.get_ylim()               # 顶部留出图例的位置
    ax_raw.set_ylim(lo_y * 1.06, hi_y * 1.30)
    ax_raw.legend(loc="upper right", ncol=min(2 * len(cols), 4), frameon=False,
                  fontsize=9, labelcolor=TEXT_PRIMARY, handlelength=1.6,
                  columnspacing=1.8)
    style_axes(ax_raw, "Time (s)", "B, raw (grey) & square envelope (Gauss)")
    ax_raw.margins(x=0)
    ax_raw.set_xlim(0, t[-1])

    if len(cols) > 1:
        ax_sq.legend(loc="upper right", ncol=min(len(cols), 3), frameon=False,
                     fontsize=9, labelcolor=TEXT_PRIMARY, handlelength=1.6)
    style_axes(ax_sq, "Time (s)", "Square envelope (Gauss)")
    ax_sq.margins(x=0)
    ax_sq.set_xlim(0, t[-1])

    # 单通道时把峰峰值直接标在方波栏里
    if len(cols) == 1:
        r = results[0]
        ax_sq.annotate(f"p-p {r['p2p']:.4f} G", xy=(0.99, 0.5),
                       xycoords="axes fraction", ha="right", va="center",
                       fontsize=10, color=TEXT_SECONDARY)

    fig.savefig(out_path, facecolor=SURFACE, bbox_inches="tight", pad_inches=0.15)
    return out_path, fig, results


def main() -> None:
    parser = argparse.ArgumentParser(description="方波包络 + 原始波形")
    parser.add_argument("files", nargs="*", default=None, help="CSV 文件")
    parser.add_argument("-o", "--out-dir", default=OUT_DIR, help="输出目录")
    parser.add_argument("--fs", type=float, default=FS, help=f"采样率 Hz，默认 {FS:g}")
    parser.add_argument("--col", default="Ib",
                        help="要画的列，逗号分隔，默认 Ib；写 all 画全部列")
    parser.add_argument("--band", default="0.35,1.75",
                        help="解调带通相对载波的倍数，默认 0.35,1.75")
    parser.add_argument("--smooth", type=float, default=0.05,
                        help="方波整形的中值滤波窗长，单位秒，默认 0.05")
    parser.add_argument("--no-show", action="store_true",
                        help="只保存图片，不弹窗显示")
    args = parser.parse_args()
    cols = None if args.col.strip().lower() == "all" else \
        [c.strip() for c in args.col.split(",") if c.strip()]
    band = tuple(float(v) for v in args.band.split(","))[:2]

    files = [Path(f) for f in args.files] if args.files else [HERE / f for f in FILES]
    out_dir = Path(args.out_dir)
    if not out_dir.is_absolute():
        out_dir = HERE / out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    tag = "all" if cols is None else "_".join(cols)
    figs = []
    for f in files:
        png, fig, res = plot_file(f, out_dir / f"{f.stem}_{tag}_square_fs{args.fs:g}.png",
                                  args.fs, cols, band, args.smooth)
        print(f"[完成] {png}")
        for r in res:
            if r["flat"]:
                print(f"       {r['col']}: 载波 {r['fc']:.3f} Hz | 包络近似恒定"
                      f"（高低差 {r['depth'] * 100:.1f}%），不做方波整形"
                      f" | 峰峰值 {r['p2p']:.4f} G")
                continue
            tail = (f"周期 {r['period']:.3f} s（{r['cycles']} 个周期）"
                    if np.isfinite(r["period"]) else "边沿太少，周期不可测")
            print(f"       {r['col']}: 载波 {r['fc']:.3f} Hz | 高/低 "
                  f"{r['hi']:.3f}/{r['lo']:.3f} G | 峰峰值 {r['p2p']:.4f} G"
                  f" | 占空比 {r['duty'] * 100:.1f}% | {tail}")
        figs.append(fig)

    if args.no_show:
        plt.close("all")
    elif matplotlib.get_backend().lower().startswith("agg"):
        print("[提示] 当前是 Agg 后端（无图形界面），只保存图片，不弹窗")
        plt.close("all")
    else:
        plt.show()


if __name__ == "__main__":
    main()
