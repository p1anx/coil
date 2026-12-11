"""用已知序列的符号起点，逐符号相干解调，绘制星座图。

每个符号：
1. 用 prior_start.locate_starts 按已知序列定位信号起点；
2. 从起点截 1 个载波周期（WIN_MS，默认 = send-ms），最小二乘拟合
       y ≈ c + a·cos(ωn) + b·sin(ωn)
   得到 I = a、Q = −b（与 coherent_constellation 相同的约定）；
3. 已知序列给出期望相位，用其估计一个全局旋转 γ（不做盲对齐、不搜网格）；
4. 输出 IEEE 风格外的普通星座图 + 相位误差统计。

参数沿用 prior_start.py（单一定义源），本文件只加解调/绘图相关常量，
直接在编辑器里改、点运行即可，没有命令行参数。

输出：
    plots/<数据名>_prior_const.png       星座图
    data/<数据名>_prior_const.csv        I/Q / 幅度 / 相位误差
"""

import os
import sys

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "main_threshold"))

from prior_start import (                                              # noqa: E402
    CSV_FILE, COLUMN, FS, PERIOD_MS, SEND_MS, FREQ_HZ, DC_PREFIX_MS,
    SEQUENCE, SEQ_OFFSET, WINDOW_MS, TOL_MS, THR,
    SURFACE, GRID, INK_SECONDARY, BLUE, RED, ORANGE,
    locate_starts, remove_dc, complex_fracs, table_index)
from verify_glrt import fit_sine                                      # noqa: E402
from extract_templates import constellation_table, kmeans1d           # noqa: E402
from drift_correct import robust_line                                 # noqa: E402

# ---------------------------------------------------------------------------
# 本文件参数（其余沿用 prior_start.py）
# ---------------------------------------------------------------------------
WIN_MS = SEND_MS            # 相干积分长度 = 1 个载波周期
F_ROT = FREQ_HZ             # 载波频率（跟随 prior_start 的 FREQ_HZ）
WAVE_WIN_MS = SEND_MS       # 同符号波形对比窗口（= 1 个载波周期）
DRIFT_BLOCK = 40           # 分段漂移校正：每段符号数
# 固件星座幅度比例（debug_main.c: QAM16_AMP_INNER/MID/OUTER = √2 : √10 : √18）
IDEAL_RADII = np.array([1.0, np.sqrt(5.0), 3.0])
SAVE_CSV = True
SHOW = True
DPI = 150

TWO_PI = 2.0 * np.pi


def plot_waves(y, cls, starts, fs, win_ms, out_path):
    """同一符号的波形叠在一个子图：16 个符号 → 4×4。"""
    tab = constellation_table()
    W = int(round(win_ms * fs / 1000.0))
    t = np.arange(W) / fs * 1000.0
    fig, axes = plt.subplots(4, 4, figsize=(16, 11), sharex=True, sharey=True,
                             facecolor=SURFACE)
    for i, ax in enumerate(axes.flat):
        segs = [y[s:s + W] for s in starts[cls == i] if s + W <= len(y)]
        for seg in segs:
            ax.plot(t, seg, color=BLUE, linewidth=0.4, alpha=0.35)
        if segs:
            ax.plot(t, np.median(np.asarray(segs), axis=0), color=ORANGE,
                    linewidth=1.0)
        frac, lev = tab[i]
        ax.set_title(f"symbol {i}: frac={frac:.4f}, level={lev}, "
                     f"n={len(segs)}", fontsize=8)
        ax.set_facecolor(SURFACE)
        ax.grid(True, color=GRID, linewidth=0.3, alpha=0.3)
    for ax in axes[-1]:
        ax.set_xlabel("时间 (ms)", color=INK_SECONDARY)
    for ax in axes[:, 0]:
        ax.set_ylabel(COLUMN, color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(out_path, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")


def main():

    df = pd.read_csv(CSV_FILE)
    if COLUMN not in df.columns:
        raise KeyError(f"CSV 中没有列 {COLUMN}，可用列: {list(df.columns)}")
    y = remove_dc(df[COLUMN].to_numpy(float), FS, DC_PREFIX_MS)

    P, seq, seq_off, ks, exp_idx, start_idx, step_val = locate_starts(
        y, FS, PERIOD_MS, SEND_MS, WINDOW_MS, TOL_MS, SEQUENCE, SEQ_OFFSET)
    ok = np.abs(step_val) >= THR
    seq_cls = (ks + seq_off) % len(seq)       # 序列序号
    exp_frac = seq[seq_cls]                   # 边缘位置 frac（起点定位用）
    exp_phase = complex_fracs(SEQUENCE)       # 复平面期望相位（alt 已折算 +0.5）

    f_rot = F_ROT
    W = int(round(WIN_MS * FS / 1000.0))
    w0 = TWO_PI * f_rot / FS

    # 解调参考点用序列期望位置（不是检测起点）：检测起点的 ±3 ms 抖动
    # 在 5 Hz 下就是 ±5°，而期望位置是精确的，常数硬件延迟被 γ 吸收
    kk, ss, ff, fp, I, Q, cc = [], [], [], [], [], [], []
    for k, s, f, f_c, c in zip(ks[ok], exp_idx[ok], exp_frac[ok],
                               exp_phase[seq_cls[ok]], seq_cls[ok]):
        if s + W > len(y):
            continue
        _, a, b = fit_sine(y[s:s + W], np.arange(W), w0)
        if not np.all(np.isfinite([a, b])):
            continue
        kk.append(int(k))
        ss.append(int(s))
        ff.append(float(f))
        fp.append(float(f_c))
        I.append(float(a))
        Q.append(float(b))
        cc.append(int(c))
    if not kk:
        raise RuntimeError("没有解出符号，检查 CSV / 序列 / 起点定位")

    ks = np.array(kk)
    ref_idx = np.array(ss)
    seq_frac = np.array(ff)          # 边缘位置 frac（alt 表原值）
    exp_frac = np.array(fp)          # 复平面期望相位
    cls = table_index(SEQUENCE, np.array(cc))   # → 标准星座表序号
    I = np.array(I)
    Q = np.array(Q)
    amp = np.hypot(I, Q)
    tab = constellation_table()
    frac_tab = np.array([t[0] for t in tab])
    lev_tab = np.array([t[1] for t in tab])
    # 幅度档位用测量聚类定（不依赖序列完整：某些符号可能未被检出）
    centers, levels = kmeans1d(amp, 3)
    # 幅度归一化基准 = 外圈（level 2）的幅度均值（即最大值方向）
    amp_max = float(np.mean(amp[levels == 2]))
    assert amp_max > 0, "外圈幅度均值为 0，检查幅度聚类"

    z = (I - 1j * Q) / amp_max
    # 已知序列直接给出期望相位 → 全局旋转一步估计
    gamma = float(np.angle(np.mean(np.exp(1j * (TWO_PI * exp_frac
                                                - np.angle(z))))))
    z_al = z * np.exp(1j * gamma)
    err = np.angle(z_al * np.exp(-1j * TWO_PI * exp_frac))

    # 分段漂移校正：逐块（DRIFT_BLOCK 个符号）稳健线性去趋势
    t_s = ref_idx / FS
    fit = np.zeros(len(err))
    for i in range(0, len(err), DRIFT_BLOCK):
        sl = slice(i, min(i + DRIFT_BLOCK, len(err)))
        if sl.stop - sl.start >= 3:
            b, a = robust_line(t_s[sl], err[sl])
            fit[sl] = a + b * t_s[sl]
    err_c = err - fit
    z_dc = z_al * np.exp(-1j * fit)

    print(f"[INFO] 符号 {len(ks)}（可达 {int(ok.sum())}），序列 {SEQUENCE} "
          f"偏移 {seq_off}，积分 {W} 点 ({WIN_MS:g} ms)")
    print(f"[INFO] 外圈均值 amp_max = {amp_max:.4f}（归一化基准）")
    print(f"[INFO] 幅度中心（内/中/外，归一化后）：{centers[0]/amp_max:.3f} / "
          f"{centers[1]/amp_max:.3f} / {centers[2]/amp_max:.3f}"
          f"（标准 1/3 : {np.sqrt(5)/3:.3f} : 1.000）")
    print(f"[INFO] 全局旋转 γ = {np.degrees(gamma):+.2f}°（已知序列直接估计）")
    print(f"[INFO] 相位误差：中位 {np.degrees(np.median(err)):+.1f}°，"
          f"std {np.degrees(np.std(err)):.1f}°，"
          f"≤10° {100*np.mean(np.abs(err) <= np.radians(10)):.0f}%")
    print(f"[INFO] 分段漂移校正（每段 {DRIFT_BLOCK} 符号）后："
          f"std {np.degrees(np.std(err_c)):.1f}°，"
          f"≤10° {100*np.mean(np.abs(err_c) <= np.radians(10)):.0f}%")

    # ---- 半周期解调对照：截 WIN_MS/2 --------------------------------------
    Wh = max(4, W // 2)
    Ih, Qh = [], []
    for s in ref_idx:
        _, a, b = fit_sine(y[s:s + Wh], np.arange(Wh), w0)
        Ih.append(a)
        Qh.append(b)
    zh = np.array(Ih) - 1j * np.array(Qh)
    _, lab_h = kmeans1d(np.abs(zh), 3)
    amp_max_h = float(np.mean(np.abs(zh)[lab_h == 2])) or 1.0
    zn_h = zh / amp_max_h
    ang_h = TWO_PI * exp_frac - np.angle(zn_h)
    gamma_h = float(np.angle(np.mean(np.exp(1j * ang_h))))
    za_h = zn_h * np.exp(1j * gamma_h)
    err_h = np.angle(za_h * np.exp(-1j * TWO_PI * exp_frac))
    fit_h = np.zeros(len(err_h))
    for i in range(0, len(err_h), DRIFT_BLOCK):
        sl = slice(i, min(i + DRIFT_BLOCK, len(err_h)))
        if sl.stop - sl.start >= 3:
            b, a = robust_line(t_s[sl], err_h[sl])
            fit_h[sl] = a + b * t_s[sl]
    z_hc = za_h * np.exp(-1j * fit_h)
    print(f"[INFO] 半周期解调（{Wh} 点，{WIN_MS / 2:g} ms）："
          f"err std {np.degrees(np.std(err_h)):.1f}°，"
          f"≤10° {100 * np.mean(np.abs(err_h) <= np.radians(10)):.0f}%；"
          f"漂移校正后 std {np.degrees(np.std(err_h - fit_h)):.1f}°")

    base = os.path.basename(CSV_FILE).rsplit(".", 1)[0]
    plots_dir = os.path.join(HERE, "plots")
    os.makedirs(plots_dir, exist_ok=True)

    # 理想点同样以外圈为 1 归一化（固件比例 1 : √5 : 3 → 1/3 : √5/3 : 1）
    ideal = (IDEAL_RADII / 3.0)[lev_tab] * np.exp(1j * TWO_PI * frac_tab)

    def draw_const(zz, ideal_pts, title, lim=None):
        fig, ax = plt.subplots(figsize=(7, 7), facecolor=SURFACE)
        sc = ax.scatter(np.real(zz), np.imag(zz), s=9, marker="o",
                        c=ks, cmap="viridis", edgecolors="none", alpha=0.70)
        cb = fig.colorbar(sc, ax=ax, fraction=0.04, pad=0.02)
        cb.set_label("符号序号（时间）", color=INK_SECONDARY, fontsize=9)
        cb.ax.tick_params(labelsize=8)
        ax.scatter(np.real(ideal_pts), np.imag(ideal_pts), s=55, marker="x",
                   color="#D55E00", linewidths=1.0, label="Ideal 16-QAM")
        ax.axhline(0, color="0.6", linewidth=0.5)
        ax.axvline(0, color="0.6", linewidth=0.5)
        ax.set_aspect("equal")
        if lim is None:
            lim = 1.06 * max(1.0, float(np.max(np.abs(np.real(zz)))),
                             float(np.max(np.abs(np.imag(zz)))))
        ax.set_xlim(-lim, lim)
        ax.set_ylim(-lim, lim)
        ax.set_xlabel("I", color=INK_SECONDARY)
        ax.set_ylabel("Q", color=INK_SECONDARY)
        ax.set_title(title + "；× = 理想 16-QAM", fontsize=9,
                     color=INK_SECONDARY)
        ax.grid(True, color=GRID, linewidth=0.4, alpha=0.4)
        ax.set_facecolor(SURFACE)
        fig.tight_layout()
        return fig

    fig = draw_const(z_al, ideal, f"原始（{len(ks)} 符号）")
    png = os.path.join(plots_dir, base + "_prior_const.png")
    fig.savefig(png, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")

    fig = draw_const(z_dc, ideal, f"分段漂移校正后（每段 {DRIFT_BLOCK} 符号）")
    png_dc = os.path.join(plots_dir, base + "_prior_const_drift.png")
    fig.savefig(png_dc, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")

    fig = draw_const(z_hc, ideal, f"半周期解调（{WIN_MS / 2:g} ms，漂移校正后）")
    png_half = os.path.join(plots_dir, base + "_prior_const_half.png")
    fig.savefig(png_half, dpi=DPI, facecolor=SURFACE, bbox_inches="tight")

    wpath = os.path.join(plots_dir, base + "_prior_wave.png")
    plot_waves(y, cls, ref_idx, FS, WAVE_WIN_MS, wpath)
    print(f"[INFO] 图片已保存: {png}, {png_dc}, {png_half}, {wpath}")

    if SAVE_CSV:
        data_dir = os.path.join(HERE, "data")
        os.makedirs(data_dir, exist_ok=True)
        out = pd.DataFrame({
            "symbol": ks,
            "seq_frac": seq_frac,
            "exp_phase_frac": exp_frac,
            "ref_idx": ref_idx,
            "amp": amp,
            "amp_norm": amp / amp_max,
            "I_norm": np.real(z_al),
            "Q_norm": np.imag(z_al),
            "phase_err_deg": np.degrees(err),
            "I_drift_corr": np.real(z_dc),
            "Q_drift_corr": np.imag(z_dc),
            "phase_err_corr_deg": np.degrees(err_c),
        })
        path = os.path.join(data_dir, base + "_prior_const.csv")
        out.to_csv(path, index=False, float_format="%.6f")
        print(f"[INFO] 已保存: {path}")

    if SHOW:
        plt.show()


if __name__ == "__main__":
    main()
