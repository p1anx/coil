"""从"竖线之后 1s"的信号中提取幅度和相位，并绘制星座图。

对每个符号：
1. 取竖线（检测到的台阶）之后的 1s 波形；
2. 最小二乘拟合正弦：y ≈ c + a·cos(ωn) + b·sin(ωn)
      幅度 A = √(a² + b²)
      相位 φ = atan2(b, a)
3. 用已知类（GLRT 检测的相位）估计全局常数旋转 Δ 并补偿；
4. 绘制 I/Q 星座图，并对照标准 16-QAM。

用法：
    python constellation_from_1s.py
    python constellation_from_1s.py --save-csv
    python constellation_from_1s.py --confident-only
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
from verify_glrt import (estimate_f0, standard_16qam_phase_fracs,
                         build_sequence)
from extract_valid_symbols import detect_symbols
from extract_templates import kmeans1d, constellation_table

# ---------------------------------------------------------------------------
# 中文与配色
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
GRAY = "#8a8985"
LEVEL_COLORS = [BLUE, GREEN_MARK, ORANGE]   # 内 / 中 / 外

TWO_PI = 2.0 * np.pi


def fit_amp_phase(seg, n, w):
    """拟合 seg ≈ c + a·cos(ωn) + b·sin(ωn)，返回 (A, φ)。"""
    X = np.column_stack([np.ones(len(n)), np.cos(w * n), np.sin(w * n)])
    coef, *_ = np.linalg.lstsq(X, seg, rcond=None)
    _, a, b = coef
    return float(np.hypot(a, b)), float(np.arctan2(b, a) % TWO_PI)


def refine_f0_from_holds(y, rows, phi0, P, S, fs, w):
    """用保持段（干净的正弦）的相位随时间的斜率，精修载波频率。

    保持段拟合相位 φ_i ≈ φ0 + ω_true·n_i，对 n_i 做线性拟合：
        ω_true = ω_est + slope
    """
    ns, phs = [], []
    for r in rows:
        k = r[0]
        base = phi0 + k * P
        seg = y[base + S:base + P]
        if len(seg) < S // 2:
            continue
        n = np.arange(len(seg))
        _, ph = fit_amp_phase(seg, n, w)
        ns.append(base + S)
        phs.append(ph)
    if len(ns) < 10:
        return w
    ns = np.asarray(ns, float)
    phs = np.unwrap(np.asarray(phs))
    slope = float(np.polyfit(ns, phs, 1)[0])
    return w + slope


def corr_amp_phase(seg, tmpl):
    """用实测模板做循环互相关：返回 (幅度, 相位)。

    seg ≈ A · tmpl(t − τ)
        A = 互相关峰值 / N       （tmpl 已归一化为单位 RMS）
        φ = 2π·τ / N
    """
    s = seg - seg.mean()
    N = len(tmpl)
    c = np.fft.irfft(np.fft.rfft(s) * np.conj(np.fft.rfft(tmpl)), n=N)
    lag = int(np.argmax(c))
    return float(c[lag] / N), float((TWO_PI * lag / N) % TWO_PI)


def coherent_fit(y, ks, js, offs, phi0, P, S, fs, w, delay_ms,
                 mode="sine", tmpl=None):
    """以"台阶 + delay_ms"为起点，取 1s 做相干解调，返回 (A, φ, 有效掩码)。"""
    d = int(round(delay_ms * fs / 1000.0))
    amps = np.zeros(len(ks))
    phis = np.zeros(len(ks))
    valid = np.zeros(len(ks), dtype=bool)
    for i, (k, j) in enumerate(zip(ks, js)):
        base = phi0 + k * P
        b0 = base + offs[j] + d
        b1 = min(b0 + S, base + P)          # 不越过符号边界
        if b1 - b0 < 200:
            continue
        seg = y[b0:b1]
        if mode == "template" and tmpl is not None and len(seg) == len(tmpl):
            amps[i], phis[i] = corr_amp_phase(seg, tmpl)
        else:
            n = np.arange(len(seg))         # 相对段起点
            amps[i], phis[i] = fit_amp_phase(seg, n, w)
        valid[i] = True
    return amps, phis, valid


def main():

    data_path = "data/rotate_with_180_bias_dc.csv"
    data_path = "test_threshold_20261126/data/rotate_with_bias_dc.csv"
    data_path = "test_threshold_20261126/data/rotate_with_180_bias_dc.csv"
    parser = argparse.ArgumentParser(
        description="从竖线后 1s 信号提取幅度/相位并画星座图")
    parser.add_argument("csv", nargs="?", default=data_path)
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0)
    parser.add_argument("--f-rot", type=float, default=0.0)
    parser.add_argument("--symbol-ms", type=float, default=2000.0)
    parser.add_argument("--send-ms", type=float, default=1000.0)
    parser.add_argument("--phi0", type=int, default=-1,
                        help="符号网格偏移（采样点）；-1 = 自动估计（默认）")
    parser.add_argument("--uncertain-gap", type=float, default=0.15)
    parser.add_argument("--score-thr", type=float, default=0.0)
    parser.add_argument("--confident-only", action="store_true")
    parser.add_argument("--delay-ms", type=float, default=0.0,
                        help="段起点相对竖线的延时（默认 0；想看 100ms 后设为 100）")
    parser.add_argument("--no-refine-f0", action="store_true",
                        help="关闭载波频率精修（默认开启：用保持段相位斜率修正 f0）")
    parser.add_argument("--no-advance-comp", action="store_true",
                        help="关闭符号间载波相位推进补偿（用精修后的 f0 补偿 ω·k·P）")
    parser.add_argument("--no-drift-comp", action="store_true",
                        help="关闭慢漂移补偿（默认开启：补偿随时间的线性相位漂移）")
    parser.add_argument("--reference", choices=["sine", "template"],
                        default="template",
                        help="相干解调参考：sine=解析正余弦拟合，"
                             "template=截取实测正弦段做互相关（默认）")
    parser.add_argument("--compare-delays", default="",
                        help="逗号分隔的延时列表，例如 0,100，生成并排星座图对比")
    parser.add_argument("--sequence",
                        choices=["none", "std", "alt", "both"], default="none")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--save-csv", action="store_true")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    # parser.add_argument("--no-show", action="store_false",dest="show", default=True)
    args = parser.parse_args()

    show = not args.no_show
    if not show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs

    f0 = args.f_rot if args.f_rot > 0 else estimate_f0(y, fs)
    w = TWO_PI * f0 / fs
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

    rows, offs = detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym,
                                args.uncertain_gap)
    if not rows:
        raise RuntimeError("没有解出符号")

    # ---- 载波频率精修（用保持段相位的线性斜率） --------------------------
    if not args.no_refine_f0:
        w_new = refine_f0_from_holds(y, rows, phi0, P, S, fs, w)
        f0_new = w_new * fs / TWO_PI
        print(f"[INFO] 频率精修：{f0:.6f} → {f0_new:.6f} Hz "
              f"(Δ={f0_new - f0:+.6f} Hz)")
        f0, w = f0_new, w_new
        rows, offs = detect_symbols(y, fs, f0, P, S, phi0, fracs, n_sym,
                                    args.uncertain_gap)

    ks = np.array([r[0] for r in rows], dtype=int)
    js = np.array([r[1] for r in rows], dtype=int)
    scores = np.array([r[2] for r in rows])
    uncertain = np.array([r[6] for r in rows], dtype=bool)
    amps_glrt = np.array([np.hypot(r[4], r[5]) for r in rows])

    keep = scores >= args.score_thr
    if args.confident_only:
        keep &= ~uncertain
    if keep.sum() == 0:
        raise RuntimeError("没有有效符号")
    ks, js = ks[keep], js[keep]
    amps_glrt = amps_glrt[keep]
    scores_k = scores[keep]
    det_frac = fracs[js]

    # ---- 参考波形：解析正弦 或 实测正弦段 --------------------------------
    tmpl = None
    tmpl_raw = None
    tmpl_idx = -1
    if args.reference == "template":
        it = int(np.argmax(amps_glrt))
        tmpl_idx = it
        bt = phi0 + ks[it] * P + S      # 该符号保持段的起点
        tmpl_raw = y[bt:bt + S].astype(float)
        tmpl = tmpl_raw - tmpl_raw.mean()
        tmpl = tmpl / np.sqrt(np.mean(tmpl ** 2))
        print(f"[INFO] 使用实测模板：符号 {ks[it]} 的保持段（1 个周期）")

    # ---- 从竖线后（可加 delay）提取 1s，做相干解调 ------------------------
    amps, phis, _valid_fit = coherent_fit(
        y, ks, js, offs, phi0, P, S, fs, w, args.delay_ms,
        mode=args.reference, tmpl=tmpl)

    print(f"[INFO] 载波 {f0:.4f} Hz，有效符号 {len(ks)}，"
          f"段起点 = 竖线后 {args.delay_ms:g} ms")

    # ---- 幅度三档 + 类别 --------------------------------------------------
    centers, levels = kmeans1d(amps, k=3)
    table = constellation_table()

    def class_of(frac, lv):
        for idx, (f, l) in enumerate(table):
            if l == lv and abs(f - frac) < 1e-3:
                return idx
        return -1

    cls = np.array([class_of(f, lv) for f, lv in zip(det_frac, levels)])
    print(f"[INFO] 幅度中心 = {np.round(centers, 4)}，比例 1 : "
          f"{centers[1]/centers[0]:.3f} : {centers[2]/centers[0]:.3f}")
    print(f"[INFO] 映射到 16 类：{int((cls >= 0).sum())}/{len(cls)}")

    # ---- 图 0：把实测模板画出来 ------------------------------------------
    if tmpl is not None:
        t1 = np.arange(S) / fs * 1000.0
        base_t = phi0 + ks[tmpl_idx] * P
        fig, axes = plt.subplots(3, 1, figsize=(13, 9), facecolor=SURFACE)

        lo = max(0, base_t - S // 2)
        hi = min(len(y), base_t + P + S // 2)
        axes[0].plot(np.arange(lo, hi) / fs, y[lo:hi], color=BLUE, linewidth=0.8)
        axes[0].axvspan((base_t + S) / fs, (base_t + 2 * S) / fs,
                        color=ORANGE, alpha=0.18, label="模板段（保持周期）")
        axes[0].axvline(base_t / fs, color=GREEN_MARK, linestyle="--",
                        linewidth=1.0, label="符号边界")
        axes[0].set_xlabel("时间 (s)", color=INK_SECONDARY)
        axes[0].set_ylabel(args.column, color=INK_SECONDARY)
        axes[0].legend(loc="upper right", frameon=False, fontsize=9)
        axes[0].grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        axes[0].set_facecolor(SURFACE)
        axes[0].set_title(f"模板来源：符号 {ks[tmpl_idx]} 的保持段",
                          color=INK_PRIMARY)

        axes[1].plot(t1, tmpl_raw, color=BLUE, linewidth=1.0, label="原始保持段")
        axes[1].plot(t1, tmpl, color=RED, linewidth=1.2,
                     label="归一化模板（零均值 / 单位 RMS）")
        axes[1].axhline(0, color=GRAY, linewidth=0.6)
        axes[1].set_xlabel("模板内时间 (ms)", color=INK_SECONDARY)
        axes[1].set_ylabel("幅值", color=INK_SECONDARY)
        axes[1].legend(loc="upper right", frameon=False, fontsize=9)
        axes[1].grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        axes[1].set_facecolor(SURFACE)

        picks = []
        for lv in range(3):
            m = np.flatnonzero(levels == lv)
            if len(m):
                picks.append(int(m[0]))
        for idx in picks:
            b = phi0 + ks[idx] * P + offs[js[idx]]
            seg = y[b:b + S]
            if len(seg) < S:
                continue
            A, ph = corr_amp_phase(seg, tmpl)
            lag = int(round(ph / TWO_PI * S)) % S
            m = seg.mean()
            p1 = A * np.roll(tmpl, lag) + m
            p2 = A * np.roll(tmpl, -lag) + m
            pred = p1 if np.mean((seg - p1) ** 2) < np.mean((seg - p2) ** 2) else p2
            axes[2].plot(t1, seg, color=BLUE, linewidth=0.8, alpha=0.6)
            axes[2].plot(t1, pred, color=RED, linestyle="--", linewidth=1.2)
        axes[2].set_xlabel("相对竖线的时间 (ms)", color=INK_SECONDARY)
        axes[2].set_ylabel(args.column, color=INK_SECONDARY)
        axes[2].set_title("实测段（蓝）与模板拟合（红虚线）", color=INK_PRIMARY)
        axes[2].grid(True, color=GRID, linewidth=0.5, alpha=0.5)
        axes[2].set_facecolor(SURFACE)

        fig.tight_layout()
        fig.savefig(f"{prefix_default(args)}_template.png", dpi=args.dpi,
                    facecolor=SURFACE, bbox_inches="tight")

    # ---- 相干解调相位 -----------------------------------------------------
    # 对每段 1s 信号，用"以段起点为参考"的本振做相干解调：
    #     I = mean(y·cos(ω·n_rel)),  Q = mean(y·sin(ω·n_rel))
    #     φ_seg = atan2(Q, I)
    # 由于段起点 = 台阶时刻，φ_seg = Δ − 2π·t_ratio，
    # 即相位里带着 QAM 的 t_ratio 信息（相差一个常数 Δ 和符号）。
    theta_class = np.array([table[c][0] if c >= 0 else np.nan
                            for c in cls]) * TWO_PI
    ok = np.isfinite(theta_class)
    if ok.any():
        d = (phis[ok] + theta_class[ok]) % TWO_PI
        delta = float(np.angle(np.mean(np.exp(1j * d))))
    else:
        delta = 0.0
    theta_qam = (delta - phis) % TWO_PI
    # 用精修后的载波频率补偿"符号间载波相位推进"：φ 里含 ω·k·P
    if not args.no_advance_comp:
        theta_qam = (theta_qam + TWO_PI * f0 * (P / fs) * ks) % TWO_PI
    err = (theta_qam - theta_class + np.pi) % TWO_PI - np.pi
    close = np.abs(err) <= np.deg2rad(13.3)
    print(f"[INFO] 相干相位：φ_seg = Δ − θ，Δ = {np.degrees(delta):.1f}°")
    print(f"[INFO] 相干相位 vs 检测相位（≤13.3°）："
          f"{int(close.sum())}/{int(ok.sum())}")
    print(f"[INFO] 相位误差 std = {np.degrees(np.std(err[ok])):.2f}°")

    theta_before = theta_qam.copy()
    drift = np.zeros_like(theta_qam)
    if not args.no_drift_comp and ok.sum() >= 10:
        # 慢漂移补偿：相位误差随时间线性增长（旋转频率估计略有偏差）
        tt = ks[ok].astype(float) * (args.symbol_ms / 1000.0)
        coef = np.polyfit(tt, err[ok], 1)
        drift[ok] = coef[0] * tt + coef[1]
        theta_qam[ok] = (theta_qam[ok] - drift[ok]) % TWO_PI
        err_c = (theta_qam - theta_class + np.pi) % TWO_PI - np.pi
        print(f"[INFO] 相位漂移 {np.degrees(coef[0]):+.4f} °/s，已补偿；"
              f"补偿前 std {np.degrees(np.std(err[ok])):.2f}°，"
              f"补偿后 {np.degrees(np.std(err_c[ok])):.2f}°")
        err = err_c
        close = np.abs(err) <= np.deg2rad(13.3)

    iq = amps * np.exp(1j * theta_qam)
    iq_before = amps * np.exp(1j * theta_before)

    # 标准星座（按测量幅度中心）
    lv_amp = np.array([centers[lv] for _, lv in table])
    iq_std = lv_amp * np.exp(1j * (np.array([f for f, _ in table]) * TWO_PI))

    # ---- 图 1：星座图 -----------------------------------------------------
    fig, ax = plt.subplots(figsize=(7, 7), facecolor=SURFACE)
    for lv in range(3):
        m = levels == lv
        if m.any():
            ax.scatter(iq.real[m], iq.imag[m], s=22, alpha=0.65,
                       color=LEVEL_COLORS[lv],
                       label=f"档 {lv}（{['内','中','外'][lv]}圈，n={int(m.sum())}）")
    ax.scatter(iq_std.real, iq_std.imag, s=150, facecolors="none",
               edgecolors=RED, linewidths=1.5, label="标准 16-QAM")
    ax.set_xlabel("I", color=INK_SECONDARY)
    ax.set_ylabel("Q", color=INK_SECONDARY)
    ax.set_aspect("equal")
    ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    ax.legend(loc="upper right", frameon=False, fontsize=8)
    ax.set_facecolor(SURFACE)
    ax.set_title("1s 信号提取的 (幅度, 相位) 星座图", color=INK_PRIMARY)
    fig.tight_layout()
    fig.savefig(f"{prefix_default(args)}_constellation.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 1b：漂移补偿前后对比 -----------------------------------------
    if not args.no_drift_comp:
        err_b = (theta_before - theta_class + np.pi) % TWO_PI - np.pi
        fig, axes = plt.subplots(1, 2, figsize=(13, 6.2), facecolor=SURFACE)
        for ax, iqq, eb, ttl in [
            (axes[0], iq_before, err_b, "补偿前"),
            (axes[1], iq, err, "补偿后"),
        ]:
            for lv in range(3):
                m = levels == lv
                if m.any():
                    ax.scatter(iqq.real[m], iqq.imag[m], s=18, alpha=0.6,
                               color=LEVEL_COLORS[lv])
            ax.scatter(iq_std.real, iq_std.imag, s=110, facecolors="none",
                       edgecolors=RED, linewidths=1.2)
            ax.set_title(f"{ttl}：相位误差 std = "
                         f"{np.degrees(np.std(eb[ok])):.2f}°",
                         fontsize=10, color=INK_PRIMARY)
            ax.set_xlabel("I", color=INK_SECONDARY)
            ax.set_ylabel("Q", color=INK_SECONDARY)
            ax.set_aspect("equal")
            ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
            ax.set_facecolor(SURFACE)
        fig.tight_layout()
        fig.savefig(f"{prefix_default(args)}_drift_compare.png", dpi=args.dpi,
                    facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：相位与幅度分布 --------------------------------------------
    fig, axes = plt.subplots(1, 2, figsize=(13, 4), facecolor=SURFACE)
    axes[0].hist(np.degrees(phis), bins=48, color=BLUE, alpha=0.8)
    axes[0].set_xlabel("相干解调相位 φ_seg (°)", color=INK_SECONDARY)
    axes[0].set_ylabel("数量", color=INK_SECONDARY)
    axes[0].grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    axes[1].hist(amps, bins=48, color=ORANGE, alpha=0.8)
    for cval in centers:
        axes[1].axvline(cval, color=RED, linestyle="--", linewidth=1.0)
    axes[1].set_xlabel("幅度 A", color=INK_SECONDARY)
    axes[1].set_ylabel("数量", color=INK_SECONDARY)
    axes[1].grid(True, color=GRID, linewidth=0.5, alpha=0.5)
    for ax in axes:
        ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix_default(args)}_dist.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：不同延时段的星座对比 --------------------------------------
    if args.compare_delays:
        delays = [float(x) for x in args.compare_delays.split(",") if x.strip()]
        n = len(delays)
        fig, axes = plt.subplots(1, n, figsize=(6.4 * n, 6), facecolor=SURFACE)
        axes = np.atleast_1d(axes)
        for ax, dly in zip(axes, delays):
            a2, p2, _ = coherent_fit(y, ks, js, offs, phi0, P, S, fs, w, dly,
                                     mode=args.reference, tmpl=tmpl)
            d2 = (p2[ok] + theta_class[ok]) % TWO_PI
            dl2 = float(np.angle(np.mean(np.exp(1j * d2))))
            th2 = (dl2 - p2) % TWO_PI
            err2 = (th2 - theta_class + np.pi) % TWO_PI - np.pi
            iq2 = a2 * np.exp(1j * th2)
            for lv in range(3):
                m = levels == lv
                ax.scatter(iq2.real[m], iq2.imag[m], s=16, alpha=0.55,
                           color=LEVEL_COLORS[lv], label=f"档{lv}")
            ax.scatter(iq_std.real, iq_std.imag, s=110, facecolors="none",
                       edgecolors=RED, linewidths=1.2)
            ax.set_title(f"竖线后 {dly:g} ms 起 1s\n"
                         f"相位误差 std={np.degrees(np.std(err2[ok])):.1f}°",
                         fontsize=9, color=INK_PRIMARY)
            ax.set_xlabel("I", color=INK_SECONDARY)
            ax.set_ylabel("Q", color=INK_SECONDARY)
            ax.set_aspect("equal")
            ax.grid(True, color=GRID, linewidth=0.5, alpha=0.5)
            ax.set_facecolor(SURFACE)
        fig.tight_layout()
        fig.savefig(f"{prefix_default(args)}_compare.png", dpi=args.dpi,
                    facecolor=SURFACE, bbox_inches="tight")

    # ---- 与已知序列对照（--sequence none 时跳过） -------------------------
    if args.sequence == "none":
        best_off = -1
        exp_frac = np.full(len(ks), np.nan)
        match = np.zeros(len(ks), dtype=bool)
        print("[INFO] 未提供已知序列（--sequence none），跳过匹配统计")
    else:
        seq = build_sequence(args.sequence)
        best_off = max(range(len(seq)),
                       key=lambda o: int(np.sum(
                           np.isclose(det_frac, seq[(ks + o) % len(seq)],
                                      atol=1e-3))))
        exp_frac = seq[(ks + best_off) % len(seq)]
        match = np.isclose(det_frac, exp_frac, atol=1e-3)
        print(f"[INFO] 已知序列偏移 {best_off}，"
              f"匹配 {int(match.sum())}/{len(match)}")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": ks,
            "class": cls,
            "amp_level": levels,
            "phase_frac_det": det_frac,
            "amp": amps,
            "phase_rad_fit": phis,
            "phase_rad_qam": theta_qam,
            "I": iq.real,
            "Q": iq.imag,
            "match": match,
            "score": scores_k,
        })
        path = os.path.join("data", os.path.basename(args.csv).rsplit(".", 1)[0]
                            + "_1s_const.csv")
        out.to_csv(path, index=False)
        print(f"[INFO] 已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix_default(args)}_*.png")

    if show:
        plt.show()


def prefix_default(args):
    if args.out_prefix:
        return args.out_prefix
    base = os.path.basename(args.csv).rsplit(".", 1)[0]
    os.makedirs("plots", exist_ok=True)
    os.makedirs("data", exist_ok=True)
    return os.path.join("plots", base + "_1s_const")


if __name__ == "__main__":
    main()
