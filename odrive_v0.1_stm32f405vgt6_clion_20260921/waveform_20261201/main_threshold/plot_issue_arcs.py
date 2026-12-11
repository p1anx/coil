"""生成"星座长弧"问题的说明图。

面板：
(a) 星座点按符号序号（时间）着色，展示每个簇沿时间被拉成弧；
(b) 三档幅度的相位误差随符号序号变化，线性拟合 + 相关系数；
(c) 阈值过零延迟示意：台阶处载波相位不同，过阈延迟不同。

用法：
    cd waveform_20261123
    python main_threshold/plot_issue_arcs.py
    python main_threshold/plot_issue_arcs.py \
        --csv main_threshold/data/rotate_with_180_bias_dc_coh_const.csv

输出：
    plots/issue_arcs.png
"""

import argparse
import os

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

from extract_templates import constellation_table, kmeans1d
from ieee_style import apply_ieee_style, ieee_figsize, save_ieee

TWO_PI = 2.0 * np.pi


def main():
    here = os.path.dirname(os.path.abspath(__file__))
    ap = argparse.ArgumentParser(description="星座长弧原因说明图")
    ap.add_argument("--csv", default=os.path.join(
        here, "data", "rotate_with_180_bias_dc_coh_const.csv"))
    ap.add_argument("--out", default=os.path.join(here, "plots", "issue_arcs"))
    ap.add_argument("--dpi", type=int, default=600)
    ap.add_argument("--no-show", action="store_true")
    args = ap.parse_args()

    if args.no_show:
        matplotlib.use("Agg")
    apply_ieee_style()

    df = pd.read_csv(args.csv)
    for c in ["symbol", "I_norm", "Q_norm", "amp_norm", "class_level",
              "phase_err_deg"]:
        if c not in df.columns:
            raise KeyError(f"CSV 缺少列 {c}，先用 coherent_constellation.py --save-csv 生成")

    ks = df["symbol"].to_numpy()
    I = df["I_norm"].to_numpy()
    Q = df["Q_norm"].to_numpy()
    amp_n = df["amp_norm"].to_numpy()
    lvl = df["class_level"].to_numpy()
    err = df["phase_err_deg"].to_numpy()

    centers, _ = kmeans1d(amp_n, 3)
    tab = constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    ideal = centers[lev_tab] * np.exp(1j * TWO_PI * frac_tab)

    fig, axes = plt.subplots(1, 3, figsize=ieee_figsize("double", 2.7))

    # (a) 按时间着色的星座
    ax = axes[0]
    sc = ax.scatter(I, Q, c=ks, cmap="viridis", s=7, marker="o",
                    edgecolors="none", alpha=0.85)
    ax.scatter(np.real(ideal), np.imag(ideal), s=55, marker="x",
               color="#D55E00", linewidths=1.0)
    ax.axhline(0, color="0.6", linewidth=0.5)
    ax.axvline(0, color="0.6", linewidth=0.5)
    ax.set_aspect("equal")
    ax.set_xlabel(r"$I$")
    ax.set_ylabel(r"$Q$")
    ax.set_title("(a) colored by symbol index", fontsize=9)
    cb = fig.colorbar(sc, ax=ax, fraction=0.046, pad=0.03)
    cb.set_label("Symbol index (time)", fontsize=8)
    cb.ax.tick_params(labelsize=7)

    # (b) 相位误差随时间
    ax = axes[1]
    styles = [(0, "#D55E00", "inner"), (1, "#0072B2", "mid"),
              (2, "#009E73", "outer")]
    for level, color, name in styles:
        m = lvl == level
        if m.sum() < 3:
            continue
        x, y = ks[m], err[m]
        b, a = np.polyfit(x, y, 1)
        corr = float(np.corrcoef(x, y)[0, 1])
        ax.plot(x, y, "o", markersize=2.0, color=color, alpha=0.55,
                markeredgewidth=0)
        ax.plot(x, a + b * x, color=color, linewidth=0.9,
                label=f"{name}: corr={corr:.2f}")
    ax.set_xlabel("Symbol index")
    ax.set_ylabel("Phase error (deg)")
    ax.set_title("(b) phase error vs time", fontsize=9)
    ax.legend(loc="lower right", fontsize=7, handletextpad=0.3)

    # (c) 阈值过零延迟示意（内圈幅度 A=0.15，阈值 0.05）
    ax = axes[2]
    fs, f, A, thr = 500.0, 1.0, 0.15, 0.05
    t = np.arange(-100, 320) / fs * 1000.0  # ms
    t0 = 0.0
    ax.axhline(thr, color="0.4", linestyle=":", linewidth=0.7)
    ax.axhline(-thr, color="0.4", linestyle=":", linewidth=0.7)
    ax.axvline(t0, color="0.3", linestyle="--", linewidth=0.8)

    for phase_deg, color, label in [(60.0, "#0072B2", "high carrier"),
                                    (0.0, "#D55E00", "zero carrier")]:
        u = np.deg2rad(phase_deg)
        y = np.zeros_like(t)
        m = t >= t0
        y[m] = A * np.sin(TWO_PI * f * t[m] / 1000.0 + u)
        ax.plot(t, y, color=color, linewidth=1.0)
        idx = np.flatnonzero(np.abs(y[m]) > thr)
        if len(idx):
            tc = t[m][idx[0]]
            ax.plot([tc], [y[m][idx[0]]], "o", color=color, markersize=4)
            if tc > 5.0:
                ax.annotate("", xy=(tc, -0.10), xytext=(t0, -0.10),
                            arrowprops=dict(arrowstyle="<->", color=color,
                                            lw=0.8))
                ax.text(tc + 8, -0.13, f"delay ≈ {tc:.0f} ms",
                        color=color, fontsize=7)
        ax.text(8, 0.175 if phase_deg > 30 else -0.175,
                f"step at {label}", color=color, fontsize=7)

    ax.set_xlabel("Time (ms)")
    ax.set_ylabel("Signal")
    ax.set_title("(c) threshold crossing delay", fontsize=9)
    ax.set_ylim(-0.20, 0.20)

    for ax in axes:
        ax.tick_params(labelsize=7)
        ax.grid(True, linewidth=0.4, alpha=0.3, linestyle=":")
    fig.tight_layout(pad=0.3)
    png = save_ieee(fig, args.out, dpi=args.dpi)
    print(f"[INFO] 图片已保存: {png}")

    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
