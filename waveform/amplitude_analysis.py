#!/usr/bin/env python3
"""两个 CSV 的 Ib 幅度分析。

做法：
  1. 去掉开头无效直线段；
  2. 用中值滤波后的电平切出高/低平台（边沿 ±40 点不计）；
  3. 每个方波周期算一次幅值 = 高平台中位数 − 低平台中位数，得到幅值随时间的序列；
  4. 统计：幅值 均值/标准差/变异系数/极值、线性漂移、交流有效值 (AC RMS)、峰峰值。

左图：每周期幅值随时间；右图：幅值相对各自均值的偏差分布（方便比较两路的稳定性）。

    python amplitude_analysis.py
    python amplitude_analysis.py a.csv b.csv --fs 500
"""

from __future__ import annotations

import argparse
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
from scipy import signal

from plot_csv_waveforms import (GRID_COLOR, SERIES_COLORS, TEXT_PRIMARY,
                                TEXT_SECONDARY, _load_csv)
from plot_ib_compare import _trim_leading_flat

HERE = Path(__file__).resolve().parent


def _cycle_amplitudes(y: np.ndarray, fs: float, guard: int = 40) -> dict:
    """逐周期测量幅值。返回时间（s）、幅值、高/低平台电平。"""
    mid = (np.percentile(y, 95) + np.percentile(y, 5)) / 2
    st = (signal.medfilt(y, 31) > mid).astype(int)  # 先滤掉纹波再判电平
    cross = np.flatnonzero(np.diff(st) != 0)

    # 每两个相邻边沿之间是一段平台，跳过边沿附近的 guard 点
    segs = []
    for a, b in zip(cross[:-1], cross[1:]):
        seg = y[a + guard:b - guard]
        if seg.size:
            segs.append((int(st[a + 1]), a, b, float(np.median(seg))))

    t, amp, hi, lo = [], [], [], []
    for (l1, a1, b1, v1), (l2, a2, b2, v2) in zip(segs[:-1], segs[1:]):
        if l1 == 1 and l2 == 0:  # 一个完整周期：先高后低
            t.append(((a1 + a2) / 2) / fs)
            amp.append(v1 - v2)
            hi.append(v1)
            lo.append(v2)
    return {"t": np.array(t), "amp": np.array(amp),
            "high": np.array(hi), "low": np.array(lo)}


def analyze(path: str | Path, column: str = "Ib", fs: float = 500.0) -> dict:
    """读一个文件，返回幅度指标。"""
    path = Path(path)
    y = _load_csv(path)[column].to_numpy()
    y = y[_trim_leading_flat(y):]
    c = _cycle_amplitudes(y, fs)

    amp = c["amp"]
    mean = float(amp.mean())
    # 线性漂移：拟合幅值随时间的斜率，换算成 %/min
    slope = float(np.polyfit(c["t"], amp, 1)[0]) if len(amp) > 1 else 0.0
    ac = y - y.mean()
    return {
        "path": path, "fs": fs, "cycles": c,
        "amp_mean": mean,
        "amp_std": float(amp.std(ddof=1)),
        "amp_cv": float(amp.std(ddof=1) / abs(mean) * 100),
        "amp_min": float(amp.min()),
        "amp_max": float(amp.max()),
        "drift_pct_per_min": slope / abs(mean) * 100 * 60,
        "rms_ac": float(np.sqrt(np.mean(ac ** 2))),
        "p2p": float(np.percentile(y, 99.9) - np.percentile(y, 0.1)),
    }


def print_table(results: list[dict]) -> None:
    print(f"\n{'文件':<24}{'幅值均值':>10}{'标准差':>9}{'CV':>8}{'最小':>10}{'最大':>10}"
          f"{'漂移':>12}{'AC有效值':>10}")
    for r in results:
        print(f"{r['path'].name:<24}{r['amp_mean']:>10.4f}{r['amp_std']:>9.4f}"
              f"{r['amp_cv']:>7.2f}%{r['amp_min']:>10.4f}{r['amp_max']:>10.4f}"
              f"{r['drift_pct_per_min']:>9.2f}%/min{r['rms_ac']:>10.4f}")


def plot_amplitude(results: list[dict], labels: list[str], out_path: Path) -> Path:
    """左：每周期幅值；中：高/低平台电平；右：幅值相对偏差分布。"""
    fig, (ax_t, ax_l, ax_h) = plt.subplots(1, 3, figsize=(16.5, 4.6), dpi=150)

    # 直方图范围覆盖两路数据的全部偏差，避免截断
    devs = [(r["cycles"]["amp"] - r["amp_mean"]) / abs(r["amp_mean"]) * 100 for r in results]
    lim = max(np.abs(d).max() for d in devs) * 1.1
    bins = np.linspace(-lim, lim, 49)

    for i, r in enumerate(results):
        c = r["cycles"]
        color = SERIES_COLORS[i % len(SERIES_COLORS)]
        ax_t.plot(c["t"], c["amp"], linewidth=1.4, marker="o", markersize=3,
                  markeredgewidth=0, color=color,
                  label=f"{labels[i]} {r['amp_mean']:.3f}（CV {r['amp_cv']:.2f}%）")
        ax_t.axhline(r["amp_mean"], color=color, linewidth=0.9,
                     linestyle="--", alpha=0.55)

        ax_l.plot(c["t"], c["high"], linewidth=1.2, color=color,
                  label=f"{labels[i]} 高电平")
        ax_l.plot(c["t"], c["low"], linewidth=1.2, linestyle="--", color=color,
                  label=f"{labels[i]} 低电平")

        ax_h.hist(devs[i], bins=bins, histtype="step", linewidth=1.4, color=color,
                  density=False, label=labels[i])

    def style(ax, title, xlabel, ylabel, ncol):
        ax.set_title(title, color=TEXT_PRIMARY, fontsize=12, loc="left", pad=26)
        ax.set_xlabel(xlabel, color=TEXT_SECONDARY, fontsize=10)
        ax.set_ylabel(ylabel, color=TEXT_SECONDARY, fontsize=10)
        ax.legend(loc="lower left", bbox_to_anchor=(0, 1.0), ncol=ncol, frameon=False,
                  fontsize=9, labelcolor=TEXT_PRIMARY, borderaxespad=0,
                  handlelength=1.6, columnspacing=1.6)
        ax.grid(True, color=GRID_COLOR, linewidth=0.7)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID_COLOR)
        ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)

    style(ax_t, "每周期幅值", "Time (s)", "Amplitude (high − low)", 2)
    style(ax_l, "平台电平", "Time (s)", "Plateau level", 4)
    style(ax_h, "幅值偏差分布", "Deviation from mean (%)", "Cycles", 2)
    ax_t.set_xlim(left=0)
    ax_l.set_xlim(left=0)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor="white", bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="两个 CSV 的 Ib 幅度分析")
    parser.add_argument("file_a", nargs="?", default=HERE / "vofa+_coil_1v.csv")
    parser.add_argument("file_b", nargs="?", default=HERE / "vofa+_slip_ring.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz，默认 500")
    parser.add_argument("--label-a", default="线圈")
    parser.add_argument("--label-b", default="线圈+滑环")
    parser.add_argument("-o", "--out", default=None, help="输出 PNG 路径")
    args = parser.parse_args()

    results = [analyze(args.file_a, args.column, args.fs),
               analyze(args.file_b, args.column, args.fs)]
    print_table(results)

    # 两路是同一套设备、同一激励时，幅值比就是这一路的衰减
    a, b = results
    ratio = b["amp_mean"] / a["amp_mean"]
    print(f"\n{args.label_b} / {args.label_a}: 幅值比 {ratio:.4f}，"
          f"衰减 {100 * (1 - ratio):.1f}%（{20 * np.log10(ratio):.1f} dB）")
    n = min(len(a["cycles"]["amp"]), len(b["cycles"]["amp"]))
    per_cycle = b["cycles"]["amp"][:n] / a["cycles"]["amp"][:n]
    print(f"逐周期比值 {per_cycle.min():.4f}–{per_cycle.max():.4f}"
          f"（衰减 {100 * (1 - per_cycle.max()):.1f}%–{100 * (1 - per_cycle.min()):.1f}%），"
          f"前半段 {per_cycle[:n // 2].mean():.4f} / 后半段 {per_cycle[n // 2:].mean():.4f}")

    out = Path(args.out) if args.out else (
        HERE / "plots" / f"amplitude_{Path(args.file_a).stem}_vs_{Path(args.file_b).stem}.png")
    png = plot_amplitude(results, [args.label_a, args.label_b], out)
    print(f"\n[完成] {png}")


if __name__ == "__main__":
    main()
