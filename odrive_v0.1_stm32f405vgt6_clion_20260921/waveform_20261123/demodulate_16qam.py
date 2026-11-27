"""16-QAM 离线解调：包络 + 跳变沿（无外部角度参考）。

信号模型（接收端）：

    s(t) = 包络(t) × sin(2π·f_rot·t + φ0) + 噪声

- sin(...) 是旋转产生的载波，f_rot 从信号本身估计；
- 包络(t) 是电流脉冲：每个符号先是一段低幅度（gap），然后跳到目标幅度；
- QAM 幅度 = 包络高平台的高度；
  QAM 相位 = 包络从低到高的跳变沿位置（相对旋转周期）。

流程：
1. 读 CSV 指定列；
2. FFT 估计载波 f_rot；
3. 带通 + Hilbert 取包络；
4. 折叠包络找符号起点；
5. 每个符号：取保持段中位数作为幅度，取包络最大导数处作为跳变沿；
6. 幅度按 1 : √5 : 3 聚类量化，相位换算成弧度；
7. 输出原信号/包络/星座图。

用法：
    python demodulate_16qam.py <csv> --column Ib
    python demodulate_16qam.py <csv> --column Ib --fs 1000 --symbol-ms 2000
    python demodulate_16qam.py <csv> --f-rot 1.0 --phase-mode carrier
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

TWO_PI = 2.0 * np.pi
PI = np.pi
ATAN13 = np.arctan(1.0 / 3.0)      # ≈ 18.43°
ATAN3 = np.arctan(3.0)             # ≈ 71.57°

# 标准方形 16-QAM 的极坐标（与 debug_main.c 的 qam16_constellation 一致）
# 幅度比例 1 : √5 : 3（对应半径 √2 : √10 : √18）
AMP_BASE = 0.5
AMP_INNER = AMP_BASE * 1.0
AMP_MID = AMP_BASE * np.sqrt(5.0)
AMP_OUTER = AMP_BASE * 3.0

CONSTELLATION = np.array([
    [0.125 * TWO_PI, AMP_INNER], [0.125 * TWO_PI, AMP_OUTER],   # 45°
    [0.375 * TWO_PI, AMP_INNER], [0.375 * TWO_PI, AMP_OUTER],   # 135°
    [0.625 * TWO_PI, AMP_INNER], [0.625 * TWO_PI, AMP_OUTER],   # 225°
    [0.875 * TWO_PI, AMP_INNER], [0.875 * TWO_PI, AMP_OUTER],   # 315°
    [ATAN13,        AMP_MID], [ATAN3,          AMP_MID],
    [PI - ATAN3,    AMP_MID], [PI - ATAN13,    AMP_MID],
    [PI + ATAN13,   AMP_MID], [PI + ATAN3,     AMP_MID],
    [TWO_PI - ATAN3, AMP_MID], [TWO_PI - ATAN13, AMP_MID],
])
CONST_PHASE = CONSTELLATION[:, 0]
CONST_AMP = CONSTELLATION[:, 1]


def estimate_carrier(x, fs, fmin=0.2, fmax=3.0):
    """FFT 估计载波频率（Hz），带抛物线插值细化。"""
    x = np.asarray(x, float)
    x = x - x.mean()
    n = len(x)
    win = np.hanning(n)
    spec = np.abs(np.fft.rfft(x * win))
    freqs = np.fft.rfftfreq(n, 1.0 / fs)
    band = (freqs >= fmin) & (freqs <= fmax)
    if not band.any():
        raise ValueError(f"频带 [{fmin}, {fmax}] Hz 内没有频点")
    idx = int(np.argmax(spec[band]))
    idx = np.flatnonzero(band)[idx]

    f0 = freqs[idx]
    if 0 < idx < len(spec) - 1:
        a, b, c = spec[idx - 1], spec[idx], spec[idx + 1]
        den = a - 2 * b + c
        if den != 0:
            delta = 0.5 * (a - c) / den      # [-0.5, 0.5] bin
            f0 += delta * (freqs[1] - freqs[0])
    return f0, spec, freqs


def bandpass(x, fs, f0, rel_bw=0.3):
    """围绕 f0 的带通，用于分离载波。"""
    lo = max(f0 * (1.0 - rel_bw), 0.02)
    hi = min(f0 * (1.0 + rel_bw), 0.45 * fs)
    if lo >= hi:
        lo, hi = 0.02, 0.45 * fs
    b, a = butter(2, [lo / (fs / 2), hi / (fs / 2)], btype="band")
    return filtfilt(b, a, x)


def smooth(x, n):
    n = max(1, int(n))
    return np.convolve(x, np.ones(n) / n, mode="same")


def estimate_symbol_period(env, fs, min_ms=200, max_ms=30000):
    """用包络自相关估计符号周期（采样点）。失败时返回 None。"""
    e = env - env.mean()
    n = len(e)
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    spec = np.fft.rfft(e, nfft)
    ac = np.fft.irfft(spec * np.conj(spec))[: n // 2]
    if ac[0] <= 0:
        return None
    ac = ac / ac[0]

    lo = max(3, int(min_ms * fs / 1000.0))
    hi = min(len(ac) - 2, int(max_ms * fs / 1000.0))
    peaks = np.flatnonzero((ac[1:-1] > ac[:-2]) & (ac[1:-1] >= ac[2:])) + 1
    peaks = peaks[(peaks >= lo) & (peaks <= hi)]
    if len(peaks) == 0:
        return None
    return int(peaks[np.argmax(ac[peaks])])


def kmeans1d(x, k=3, iters=100):
    """一维 k-means，返回排序后的中心和每个点的类别（按中心升序 0..k-1）。"""
    x = np.asarray(x, float)
    centers = np.percentile(x, np.linspace(100.0 / (2 * k), 100 - 100.0 / (2 * k), k))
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
    labels = remap[labels]
    centers = centers[order]
    return centers, labels


def find_rising_edge(seg, search_end_frac=0.65):
    """在符号窗口前半段找包络从低到高的跳变沿（返回浮点索引）。

    阈值取"低平台 10% 分位"与"高平台 90% 分位"的中点，
    找第一次 below -> above 的穿越并线性插值。
    """
    n = len(seg)
    m = max(3, int(search_end_frac * n))
    part = seg[:m]
    lo = float(np.percentile(part, 10))
    hi = float(np.percentile(seg[n // 2:], 90))
    if hi <= lo:
        hi = float(np.max(part))
    thr = 0.5 * (lo + hi)

    below = part < thr
    for i in range(1, len(part)):
        if below[i - 1] and not below[i]:
            y0, y1 = part[i - 1], part[i]
            if y1 != y0:
                return (i - 1) + (thr - y0) / (y1 - y0)
            return float(i)
    # 没找到穿越：退化为最大正导数
    return float(np.argmax(np.diff(part))) if len(part) > 1 else 0.0


def demodulate(y, fs, f_rot, symbol_period):
    """返回每个符号的 (幅度, 相位, 跳变沿索引, 符号起点索引)。"""
    t = np.arange(len(y)) / fs

    # 1) 载波分离 -> 包络与载波相位
    yb = bandpass(y, fs, f_rot)
    analytic = hilbert(yb)
    env = np.abs(analytic)
    env = smooth(env, max(3, int(0.01 * fs)))   # 10ms 平滑

    # 2) 符号同步：折叠包络，最小值处为 gap
    n_sym = len(env) // symbol_period
    if n_sym < 1:
        raise RuntimeError("数据长度不足一个符号周期")
    grid = env[: n_sym * symbol_period].reshape(n_sym, symbol_period)
    ref_phase = int(np.argmin(grid.mean(axis=0)))

    amps, phases, jumps, starts = [], [], [], []
    n_use = (len(env) - ref_phase) // symbol_period
    for k in range(n_use):
        s = ref_phase + k * symbol_period
        e = s + symbol_period
        seg = env[s:e]
        if len(seg) < 10:
            continue

        # 幅度：取符号后半段（保持段）的中位数，最干净
        half = len(seg) // 2
        plateau = np.median(seg[half:])
        amps.append(plateau)

        # 跳变沿：包络从低平台第一次穿过中值阈值的位置（带插值）
        j = find_rising_edge(seg)
        jumps.append(int(round(s + j)))
        starts.append(s)

        # 相位：
        #   edge    = 跳变沿相对符号起点的时间 / 旋转周期
        #   carrier = 跳变沿时刻的载波瞬时相位
        if PHASE_MODE == "carrier":
            theta = np.angle(analytic[int(round(s + j))])
        else:
            theta = TWO_PI * (j / fs) * f_rot
        phases.append(theta % TWO_PI)

    return (np.array(amps), np.array(phases) % TWO_PI,
            np.array(jumps), np.array(starts), env, analytic)


PHASE_MODE = "edge"   # 由 main() 设置


def fit_phase_offset(phases, amp_labels, centers):
    """用已分类的幅度，把测量相位对齐到最近星座点的圆形平均偏移。"""
    offsets = []
    for theta, lab in zip(phases, amp_labels):
        if lab < 0 or lab >= len(centers) or len(centers) != 3:
            continue
        # 每个幅度档对应的星座相位集合
        if lab == 0:
            cand = CONST_PHASE[np.isclose(CONST_AMP, AMP_INNER)]
        elif lab == 1:
            cand = CONST_PHASE[np.isclose(CONST_AMP, AMP_MID)]
        else:
            cand = CONST_PHASE[np.isclose(CONST_AMP, AMP_OUTER)]
        if len(cand) == 0:
            continue
        diff = (cand - theta + PI) % TWO_PI - PI
        offsets.append(diff[np.argmin(np.abs(diff))])
    if not offsets:
        return 0.0
    return float(np.angle(np.mean(np.exp(1j * np.array(offsets)))))


def main():
    global PHASE_MODE
    data_path = "data/16qam_with_rotate.csv"

    parser = argparse.ArgumentParser(description="16-QAM 离线解调（包络 + 跳变沿）")
    parser.add_argument("csv",nargs="?", default=data_path, help="接收信号 CSV")
    parser.add_argument("--column", default="Ib", help="信号列名（默认 Ib）")
    parser.add_argument("--fs", type=float, default=500.0, help="采样率 Hz（默认 500）")
    parser.add_argument("--f-rot", type=float, default=0.0,
                        help="载波频率 Hz，0 = 从信号估计")
    parser.add_argument("--symbol-ms", type=float, default=2000.0,
                        help="符号周期 ms（含保持段，默认 2000）")
    parser.add_argument("--phase-mode", choices=["edge", "carrier"], default="edge",
                        help="相位解调：edge=跳变沿时间（默认），carrier=跳变时刻载波相位")
    parser.add_argument("--fit-offset", action="store_true",
                        help="自动估计并补偿星座公共相位偏移")
    parser.add_argument("--out-prefix", default=None)
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")
    PHASE_MODE = args.phase_mode

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs

    # 载波
    if args.f_rot > 0:
        f_rot, spec, freqs = args.f_rot, None, None
        print(f"[INFO] 使用手动载波 f_rot = {f_rot:.4f} Hz")
    else:
        f_rot, spec, freqs = estimate_carrier(y, fs)
        print(f"[INFO] 估计载波 f_rot = {f_rot:.4f} Hz  (T = {1/f_rot*1000:.1f} ms)")

    symbol_period = int(round(args.symbol_ms * fs / 1000.0))
    if symbol_period < 10:
        raise ValueError("符号周期太小")

    amps, phases, jumps, starts, env, analytic = demodulate(
        y, fs, f_rot, symbol_period)

    if len(amps) == 0:
        raise RuntimeError("没有解出任何符号")

    centers, labels = kmeans1d(amps, k=3)
    print(f"[INFO] 符号数 = {len(amps)}，幅度聚类中心 = {np.round(centers, 3)}")
    if centers[0] > 0:
        print(f"[INFO] 聚类比例 = 1 : {centers[1]/centers[0]:.3f} : "
              f"{centers[2]/centers[0]:.3f}  (标准 1 : 2.236 : 3)")

    offset = 0.0
    if args.fit_offset:
        offset = fit_phase_offset(phases, labels, centers)
        phases = (phases + offset) % TWO_PI
        print(f"[INFO] 星座相位偏移补偿 = {np.degrees(offset):.2f}°")

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0] + "_demod"
    t = np.arange(len(y)) / fs

    # --- 图 1：原信号 + 符号边界 + 跳变沿 ---
    fig, ax = plt.subplots(figsize=(14, 4.5), facecolor=SURFACE)
    ax.plot(t, y, color=BLUE, linewidth=0.5)
    for i, s in enumerate(starts):
        ax.axvline(s / fs, color=RED, linewidth=0.5, alpha=0.5,
                   label="符号起点" if i == 0 else None)
    for i, j in enumerate(jumps):
        ax.plot(j / fs, y[j], "o", color=ORANGE, markersize=3,
                label="跳变沿" if i == 0 else None)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_signal.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 图 2：包络 + 幅度判决 ---
    fig, ax = plt.subplots(figsize=(14, 3.8), facecolor=SURFACE)
    ax.plot(t, env, color=GREEN, linewidth=0.8, label="包络")
    ax.axhline(centers[0], color=RED, linestyle="--", linewidth=0.8,
               label="量化电平")
    ax.axhline(centers[1], color=RED, linestyle="--", linewidth=0.8)
    ax.axhline(centers[2], color=RED, linestyle="--", linewidth=0.8)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel("包络", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_envelope.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 图 3：I-Q 星座 ---
    # 幅度按聚类中心归一化到标准三档，便于和星座对照
    amp_scaled = np.empty_like(amps)
    level_vals = np.array([AMP_INNER, AMP_MID, AMP_OUTER])
    amp_scaled[labels == 0] = level_vals[0]
    amp_scaled[labels == 1] = level_vals[1]
    amp_scaled[labels == 2] = level_vals[2]

    iq = amp_scaled * np.exp(1j * phases)
    const_iq = CONST_AMP * np.exp(1j * CONST_PHASE)

    fig, ax = plt.subplots(figsize=(6.5, 6.5), facecolor=SURFACE)
    ax.scatter(iq.real, iq.imag, s=28, alpha=0.65, color=BLUE, label="解调符号")
    ax.scatter(const_iq.real, const_iq.imag, s=120, facecolors="none",
               edgecolors=RED, linewidths=1.6, label="标准 16-QAM")
    ax.set_xlabel("I", color=INK_SECONDARY)
    ax.set_ylabel("Q", color=INK_SECONDARY)
    ax.set_aspect("equal")
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    ax.set_title("16-QAM 星座", color=INK_PRIMARY)
    fig.tight_layout()
    fig.savefig(f"{prefix}_constellation.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 控制台判决表 ---
    print("\n符号  幅度(原始)  幅度档  相位(rad)  相位(deg)")
    for k in range(min(len(amps), 32)):
        print(f"{k:4d}  {amps[k]:10.4f}  {labels[k]:6d}  "
              f"{phases[k]:9.4f}  {np.degrees(phases[k]):9.2f}")
    if len(amps) > 32:
        print(f"... 共 {len(amps)} 个符号")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
