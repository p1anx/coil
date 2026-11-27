"""频率修正前后星座对比。

三幅并排：
  (a) 修正前：f = FFT 估计值，不做相位推进补偿
  (b) 修正后：f 由保持段相位斜率精修 + 相位推进补偿
  (c) 再叠加残余线性漂移补偿

用法：
    python compare_freq_correction.py
    python compare_freq_correction.py data/rotate_with_bias_dc.csv --save-csv
"""

import argparse
import os
import sys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from verify_glrt import (estimate_f0, standard_16qam_phase_fracs)
from extract_valid_symbols import detect_symbols
from extract_templates import kmeans1d, constellation_table
from constellation_from_1s import (coherent_fit, refine_f0_from_holds)

# ---------------------------------------------------------------------------
_CJK_CANDIDATES = [
    "Noto Sans CJK SC", "Noto Sans CJK JP", "Source Han Sans SC",
    "WenQuanYi Micro Hei", "WenQuanYi Zen Hei", "Microsoft YaHei",
    "SimHei", "Droid Sans Fallback",
]
_available = {f.name for f in font_manager.fontManager.ttflist}
_cjk = [f for f in _CJK_CANDIDATES if f in _available]
if _cjk:
    plt.rcParams["font.sans-serif"] = _cjk + ["DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

SURFACE = "#fcfcfb"
GRID = "#d9d8d4"
INK_PRIMARY = "#0b0b0b"
INK_SECONDARY = "#52514e"
BLUE = "#2a78d6"
RED = "#e34948"
ORANGE = "#eb6834"
GREEN_MARK = "#1baf7a"
LEVEL_COLORS = [BLUE, GREEN_MARK, ORANGE]

TWO_PI = 2.0 * np.pi


def main():
    parser = argparse.ArgumentParser(description="频率修正前后星座对比")
    parser.add_argument("csv", nargs="?", default="data/rotate_with_180_bias_dc.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=-1,
                        help="符号网格偏移（采样点）；-1 = 自动估计（默认）")
    parser.add_argument("--uncertain-gap", type=float, default=0.15)
    parser.add_argument("--score-thr", type=float, default=0.0)
    parser.add_argument("--out", default="plots/freq_correction_compare.png")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    y = df[args.column].to_numpy(float)
    fs = args.fs
    P = int(round(args.symbol_ms * fs / 1000.0))
    S = int(round(args.send_ms * fs / 1000.0))
    fracs = standard_16qam_phase_fracs()
    if args.phi0 < 0:
        from find_edges_block import estimate_phi0
        phi0 = estimate_phi0(y, fs, P, S, fracs)
        print(f"[INFO] 自动估计 phi0 = {phi0} ({phi0/fs*1000:.1f} ms)")
    else:
        phi0 = args.phi0 % P
    n_sym = (len(y) - phi0) // P

    f_est = estimate_f0(y, fs)
    w_est = TWO_PI * f_est / fs
    rows, offs = detect_symbols(y, fs, f_est, P, S, phi0, fracs, n_sym,
                                args.uncertain_gap)
    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    uncertain = np.array([r[6] for r in rows], dtype=bool)
    amps_glrt = np.array([np.hypot(r[4], r[5]) for r in rows])
    keep = scores >= args.score_thr
    ks, js, amps_glrt = ks[keep], js[keep], amps_glrt[keep]
    det_frac = fracs[js]

    # ---- 修正前：用 FFT 估计频率，不做相位推进补偿 -----------------------
    amps_b, phis_b, _ = coherent_fit(y, ks, js, offs, phi0, P, S, fs, w_est,
                                     0.0, mode="sine")
    centers, levels = kmeans1d(amps_b, k=3)
    table = constellation_table()

    def class_of(frac, lv):
        for idx, (f, l) in enumerate(table):
            if l == lv and abs(f - frac) < 1e-3:
                return idx
        return -1

    cls = np.array([class_of(f, lv) for f, lv in zip(det_frac, levels)])
    theta_class = np.array([table[c][0] if c >= 0 else np.nan
                            for c in cls]) * TWO_PI
    ok = np.isfinite(theta_class)

    def derotate(phis):
        d = (phis[ok] + theta_class[ok]) % TWO_PI
        delta = float(np.angle(np.mean(np.exp(1j * d))))
        return (delta - phis) % TWO_PI

    theta_b = derotate(phis_b)
    err_b = (theta_b - theta_class + np.pi) % TWO_PI - np.pi

    # ---- 修正后：频率精修 + 相位推进补偿 --------------------------------
    w_ref = refine_f0_from_holds(y, rows, phi0, P, S, fs, w_est)
    f_ref = w_ref * fs / TWO_PI
    rows2, offs2 = detect_symbols(y, fs, f_ref, P, S, phi0, fracs, n_sym,
                                  args.uncertain_gap)
    ks2 = np.array([r[0] for r in rows2], dtype=int)
    js2 = np.array([r[1] for r in rows2], dtype=int)
    sc2 = np.array([r[2] for r in rows2])
    kp2 = sc2 >= args.score_thr
    ks2, js2 = ks2[kp2], js2[kp2]
    det_frac2 = fracs[js2]

    amps_f, phis_f, _ = coherent_fit(y, ks2, js2, offs2, phi0, P, S, fs, w_ref,
                                     0.0, mode="sine")
    centers2, levels2 = kmeans1d(amps_f, k=3)
    cls2 = np.array([class_of(f, lv) for f, lv in zip(det_frac2, levels2)])
    theta_class2 = np.array([table[c][0] if c >= 0 else np.nan
                             for c in cls2]) * TWO_PI
    ok2 = np.isfinite(theta_class2)

    d2 = (phis_f[ok2] + theta_class2[ok2]) % TWO_PI
    delta2 = float(np.angle(np.mean(np.exp(1j * d2))))
    theta_f = (delta2 - phis_f) % TWO_PI
    # 相位推进补偿：θ += 2π·f·(P/fs)·k
    theta_f = (theta_f + TWO_PI * f_ref * (P / fs) * ks2) % TWO_PI
    err_f = (theta_f - theta_class2 + np.pi) % TWO_PI - np.pi

    # ---- 再叠加残余线性漂移补偿 -----------------------------------------
    theta_d = theta_f.copy()
    tt = ks2[ok2].astype(float) * (args.symbol_ms / 1000.0)
    coef = np.polyfit(tt, err_f[ok2], 1)
    theta_d[ok2] = (theta_f[ok2] - (coef[0] * tt + coef[1])) % TWO_PI
    err_d = (theta_d - theta_class2 + np.pi) % TWO_PI - np.pi

    print(f"[INFO] f_est = {f_est:.6f} Hz，f_ref = {f_ref:.6f} Hz")
    print(f"[INFO] 修正前 std = {np.degrees(np.std(err_b[ok])):.2f}°")
    print(f"[INFO] 修正后 std = {np.degrees(np.std(err_f[ok2])):.2f}°")
    print(f"[INFO] + 漂移补偿 std = {np.degrees(np.std(err_d[ok2])):.2f}°")

    # ---- 绘图：三幅并排 ---------------------------------------------------
    lv_amp = np.array([centers[lv] for _, lv in table])
    iq_std = lv_amp * np.exp(1j * (np.array([f for f, _ in table]) * TWO_PI))

    iq_b = amps_b * np.exp(1j * theta_b)
    iq_f = amps_f * np.exp(1j * theta_f)
    iq_d = amps_f * np.exp(1j * theta_d)

    fig, axes = plt.subplots(1, 3, figsize=(19, 6.2), facecolor=SURFACE)
    for ax, iqq, lv, eb, o, ttl in [
        (axes[0], iq_b, levels, err_b, ok,
         f"修正前（f={f_est:.6f} Hz）"),
        (axes[1], iq_f, levels2, err_f, ok2,
         f"频率修正后（f={f_ref:.6f} Hz）"),
        (axes[2], iq_d, levels2, err_d, ok2, "再叠加残余漂移补偿"),
    ]:
        for l in range(3):
            m = lv == l
            if m.any():
                ax.scatter(iqq.real[m], iqq.imag[m], s=16, alpha=0.6,
                           color=LEVEL_COLORS[l])
        ax.scatter(iq_std.real, iq_std.imag, s=110, facecolors="none",
                   edgecolors=RED, linewidths=1.2)
        ax.set_title(f"{ttl}\n相位误差 std = {np.degrees(np.std(eb[o])):.2f}°",
                     fontsize=10, color=INK_PRIMARY)
        ax.set_xlabel("I", color=INK_SECONDARY)
        ax.set_ylabel("Q", color=INK_SECONDARY)
        ax.set_aspect("equal")
        ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        ax.set_facecolor(SURFACE)
    fig.tight_layout()
    os.makedirs(os.path.dirname(args.out) or ".", exist_ok=True)
    fig.savefig(args.out, dpi=args.dpi, facecolor=SURFACE, bbox_inches="tight")
    print(f"[INFO] 已保存: {args.out}")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
