"""16-QAM 解调 —— 方案 A：小幅度标志位（L）/ 目标幅度（A）中点阈值。

信号结构（每个符号）：

    周期起点 ── 标志位 L（时长 t_ratio·T）── 跳变到目标幅度 A ── 保持
                 ↑ 旋转残余的小幅度 sin          ↑ 调制信号

本脚本的做法：
1. 从信号估计载波 f_rot，带通 + Hilbert 取包络；
2. 折叠包络找标志位段（最低平台）→ 得到全局标志位电平 L；
3. 每个符号取保持段中位数作为目标幅度 A；
4. **阈值 = (L + A) / 2**，包络第一次上穿该阈值的点即跳变沿；
5. 相位 = 跳变沿相对符号起点的时间 / 旋转周期（或取载波瞬时相位）；
6. 幅度按 1 : √5 : 3 聚类量化，输出星座与判决。

用法：
    python demodulate_marker.py
    python demodulate_marker.py data/16qam_with_rotate.csv --column Ib
    python demodulate_marker.py --phase-mode carrier --save-csv
"""

import argparse

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager
from scipy.signal import butter, filtfilt, hilbert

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
GREEN = "#1baf7a"
GRAY = "#8a8985"

TWO_PI = 2.0 * np.pi
PI = np.pi

# 标准方形 16-QAM 的幅度比例（仅用于检查聚类比例，不做绝对电压判决）
AMP_RATIO = np.array([1.0, np.sqrt(5.0), 3.0])


def estimate_carrier(x, fs, fmin=0.2, fmax=3.0):
    """FFT 估计载波频率（Hz），带抛物线插值细化。"""
    x = np.asarray(x, float)
    x = x - x.mean()
    n = len(x)
    spec = np.abs(np.fft.rfft(x * np.hanning(n)))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    band = (freqs >= fmin) & (freqs <= fmax)
    if not band.any():
        raise ValueError(f"频带 [{fmin}, {fmax}] Hz 内没有频点")
    idx = int(np.flatnonzero(band)[np.argmax(spec[band])])

    f0 = freqs[idx]
    if 0 < idx < len(spec) - 1:
        a, b, c = spec[idx - 1], spec[idx], spec[idx + 1]
        den = a - 2 * b + c
        if den != 0:
            f0 += 0.5 * (a - c) / den * (freqs[1] - freqs[0])
    return f0


def bandpass(x, fs, f0, rel_bw=0.3):
    lo = max(f0 * (1.0 - rel_bw), 0.02)
    hi = min(f0 * (1.0 + rel_bw), 0.45 * fs)
    if lo >= hi:
        lo, hi = 0.02, 0.45 * fs
    b, a = butter(2, [lo / (fs / 2), hi / (fs / 2)], btype="band")
    return filtfilt(b, a, x)


def smooth(x, n):
    n = max(1, int(n))
    return np.convolve(x, np.ones(n) / n, mode="same")


def find_rising_edge(seg, threshold, search_frac=0.65):
    """包络第一次上穿 threshold 的位置（浮点索引）；找不到时返回 None。"""
    m = max(3, int(search_frac * len(seg)))
    part = seg[:m]
    below = part < threshold
    for i in range(1, len(part)):
        if below[i - 1] and not below[i]:
            y0, y1 = part[i - 1], part[i]
            if y1 != y0:
                return (i - 1) + (threshold - y0) / (y1 - y0)
            return float(i)
    return None


def kmeans1d(x, k=3, iters=100):
    x = np.asarray(x, float)
    centers = np.percentile(x, np.linspace(100.0 / (2 * k),
                                          100 - 100.0 / (2 * k), k))
    labels = np.zeros(len(x), dtype=int)
    for _ in range(iters):
        labels = np.argmin(np.abs(x[:, None] - centers[None, :]), axis=1)
        new = centers.copy()
        for i in range(k):
            m = labels == i
            if m.any():
                new[i] = x[m].mean()
        if np.allclose(new, centers):
            break
        centers = new
    order = np.argsort(centers)
    remap = np.empty(k, dtype=int)
    remap[order] = np.arange(k)
    return centers[order], remap[labels]


def main():
    parser = argparse.ArgumentParser(
        description="16-QAM 解调（方案 A：小幅标志位，阈值取 (L+A)/2）")
    parser.add_argument("csv", nargs="?",
                        default="data/16qam_with_rotate.csv",
                        help="接收信号 CSV（默认 data/16qam_with_rotate.csv）")
    parser.add_argument("--column", default="Ib", help="信号列名（默认 Ib）")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz（默认 500）")
    parser.add_argument("--f-rot", type=float, default=0.0,
                        help="载波频率 Hz，0 = 从信号估计")
    parser.add_argument("--symbol-ms", type=float, default=2000.0,
                        help="符号周期 ms（含保持段，默认 2000）")
    parser.add_argument("--phase-mode", choices=["edge", "carrier"], default="edge",
                        help="相位解调：edge=跳变沿时间（默认），carrier=跳变时刻载波相位")
    parser.add_argument("--envelope", choices=["std", "hilbert"], default="std",
                        help="包络算法：std=局部标准差（默认），hilbert=带通+Hilbert")
    parser.add_argument("--save-csv", action="store_true", help="保存每个符号的判决结果")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs
    t = np.arange(len(y)) / fs

    # ---- 1) 载波与包络 -----------------------------------------------------
    f_rot = args.f_rot if args.f_rot > 0 else estimate_carrier(y, fs)
    print(f"[INFO] 载波 f_rot = {f_rot:.4f} Hz  (T = {1000/f_rot:.1f} ms)")

    yb = bandpass(y, fs, f_rot)
    analytic = hilbert(yb)

    if args.envelope == "std":
        # 局部幅度：滑动标准差，窗长 ≈ 一个旋转周期
        w = max(3, int(fs / f_rot))
        kern = np.ones(w) / w
        m = np.convolve(y, kern, mode="same")
        m2 = np.convolve(y * y, kern, mode="same")
        env = np.sqrt(np.maximum(m2 - m * m, 0.0))
        env = smooth(env, max(3, int(0.02 * fs)))
    else:
        env = smooth(np.abs(analytic), max(3, int(0.01 * fs)))

    # ---- 2) 符号同步 + 标志位电平 L ---------------------------------------
    P = int(round(args.symbol_ms * fs / 1000.0))
    if P < 10:
        raise ValueError("符号周期太小")
    n_grid = len(env) // P
    if n_grid < 1:
        raise RuntimeError("数据长度不足一个符号周期")

    folded = env[: n_grid * P].reshape(n_grid, P).mean(axis=0)
    ref_phase = int(np.argmin(folded))
    # 标志位电平 L：折叠后最低 5% 区域的均值（小幅度 sin 的平台）
    low_region = np.sort(folded)[: max(1, int(0.05 * P))]
    L = float(np.mean(low_region))
    print(f"[INFO] 符号周期 = {P} 点 ({args.symbol_ms:g} ms)，"
          f"符号起点相位 = {ref_phase}，标志位电平 L = {L:.4f}")

    # ---- 3) 逐符号：A、阈值 (L+A)/2、跳变沿 -------------------------------
    n_use = (len(env) - ref_phase) // P
    amps, phases, jumps, starts, thrs, levels = [], [], [], [], [], []
    for k in range(n_use):
        s = ref_phase + k * P
        seg = env[s:s + P]

        # 目标幅度 A：取保持段（后半段）中位数
        A = float(np.median(seg[len(seg) // 2:]))
        if A <= L:
            continue

        thr = 0.5 * (L + A)                    # 方案 A 的核心：L 与 A 的中点
        edge = find_rising_edge(seg, thr)
        if edge is None:
            continue

        amps.append(A)
        thrs.append(thr)
        jumps.append(s + int(round(edge)))
        starts.append(s)

        if args.phase_mode == "carrier":
            theta = np.angle(analytic[int(round(s + edge))])
        else:
            theta = TWO_PI * (edge / fs) * f_rot
        phases.append(theta % TWO_PI)

    if not amps:
        raise RuntimeError("没有解出任何符号，请检查参数（fs / symbol-ms / 列名）")

    amps = np.array(amps)
    phases = np.array(phases) % TWO_PI
    thrs = np.array(thrs)

    centers, labels = kmeans1d(amps, k=3)
    print(f"[INFO] 符号数 = {len(amps)}，目标幅度聚类中心 = {np.round(centers, 4)}")
    if centers[0] > 0:
        r = centers / centers[0]
        print(f"[INFO] 聚类比例 = 1 : {r[1]:.3f} : {r[2]:.3f}"
              f"  (标准 1 : {AMP_RATIO[1]:.3f} : {AMP_RATIO[2]:.3f})")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_marker"

    # ---- 图 1：方案 A 原理示意（局部放大几个符号） ------------------------
    n_show = min(4, len(amps))
    idx_show = np.linspace(0, len(amps) - 1, n_show).astype(int)
    fig, axes = plt.subplots(n_show, 1, figsize=(11, 2.4 * n_show), facecolor=SURFACE)
    axes = np.atleast_1d(axes)
    for ax, k in zip(axes, idx_show):
        s = starts[k]
        seg = env[s:s + P]
        x = np.arange(len(seg)) / fs * 1000.0   # 符号内时间，ms
        edge = jumps[k] - s

        ax.plot(x, seg, color=BLUE, linewidth=1.2, label="包络")
        ax.axhline(L, color=GRAY, linestyle="--", linewidth=1.0, label="标志位 L")
        ax.axhline(amps[k], color=GREEN, linestyle="--", linewidth=1.0, label="目标幅度 A")
        ax.axhline(thrs[k], color=RED, linestyle="--", linewidth=1.0,
                   label="阈值 (L+A)/2")
        ax.axvline(edge / fs * 1000.0, color=ORANGE, linewidth=1.5, label="跳变沿")
        ax.axvspan(0, edge / fs * 1000.0, color=ORANGE, alpha=0.06)
        ax.set_xlim(0, x[-1])
        ax.set_ylabel("包络", color=INK_SECONDARY)
        ax.set_title(f"符号 {k}：A={amps[k]:.3f}，阈值={thrs[k]:.3f}",
                     color=INK_PRIMARY, fontsize=10)
        ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
        ax.set_facecolor(SURFACE)
        if k == idx_show[0]:
            ax.legend(loc="lower right", frameon=False, fontsize=8, ncol=2)
    axes[-1].set_xlabel("符号内时间 (ms)", color=INK_SECONDARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_principle.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 2：原信号 + 符号起点 + 跳变沿 --------------------------------
    fig, ax = plt.subplots(figsize=(14, 4.2), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.5, label=args.column)
    for i, s in enumerate(starts):
        ax.axvline(s / fs, color=RED, linewidth=0.4, alpha=0.4,
                   label="符号起点" if i == 0 else None)
    for i, j in enumerate(jumps):
        ax.plot(j / fs, y[j], "o", color=ORANGE, markersize=2.5,
                label="跳变沿" if i == 0 else None)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_signal.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 图 3：星座 ------------------------------------------------------
    level_vals = np.array([1.0 / 3.0, np.sqrt(5.0) / 3.0, 1.0])  # 相对外圈
    amp_scaled = level_vals[labels]
    iq = amp_scaled * np.exp(1j * phases)

    fig, ax = plt.subplots(figsize=(6.2, 6.2), facecolor=SURFACE)
    ax.scatter(iq.real, iq.imag, s=26, alpha=0.6, color=BLUE, label="解调符号")
    ax.set_xlabel("I", color=INK_SECONDARY)
    ax.set_ylabel("Q", color=INK_SECONDARY)
    ax.set_aspect("equal")
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.set_facecolor(SURFACE)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_title("16-QAM 星座（方案 A）", color=INK_PRIMARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_constellation.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # ---- 控制台判决表 ----------------------------------------------------
    print("\n符号  幅度A   阈值   幅度档  相位(rad)  相位(deg)")
    for k in range(min(len(amps), 32)):
        print(f"{k:4d}  {amps[k]:7.4f}  {thrs[k]:6.4f}  {labels[k]:5d}  "
              f"{phases[k]:9.4f}  {np.degrees(phases[k]):9.2f}")
    if len(amps) > 32:
        print(f"... 共 {len(amps)} 个符号")

    if args.save_csv:
        out = pd.DataFrame({
            "symbol": np.arange(len(amps)),
            "amplitude": amps,
            "threshold": thrs,
            "level": labels,
            "phase_rad": phases,
            "phase_deg": np.degrees(phases),
        })
        path = f"{prefix}_decisions.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 判决结果已保存: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
