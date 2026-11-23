"""按周期提取 Ib 波形，并以"幅度最小处"为周期起点对齐。

背景：线圈旋转后，PWM 为 0 的那段仍然有感应波形，但幅度最小，
这个位置作为周期起点。脚本流程：

1. 读取 CSV 的 Ib 列；
2. 自动检测周期长度（自相关），也可用 --period-samples 指定；
3. 用滑动峰峰值作为"局部幅度"，跨周期折叠平均，找到幅度最小的相位；
4. 以该相位为起点，把信号切成等长周期段；
5. 输出：原图（标出对齐点）、对齐后叠加图、周期堆叠图，可选保存对齐后的数据。

用法：
    python extract_periods.py
    python extract_periods.py period_2s_1Hz_16qam.csv --period-samples 1000
    python extract_periods.py --save-csv
"""

import argparse

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from matplotlib import font_manager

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


def local_amplitude(seg, window):
    """周期内局部幅度：环形滑动标准差（窗长建议 ≈ 载波的一个周期）。

    用标准差而不是峰峰值，可以排除"缓慢爬升/下降"造成的假幅度；
    环形处理保证周期边界连续。
    """
    window = max(3, int(window))
    x = np.concatenate([seg, seg, seg])
    kern = np.ones(window) / window
    m = np.convolve(x, kern, mode="same")[len(seg):2 * len(seg)]
    m2 = np.convolve(x * x, kern, mode="same")[len(seg):2 * len(seg)]
    return np.sqrt(np.maximum(m2 - m * m, 0.0))


def detect_period_samples(y, min_lag=100):
    """用自相关估计周期长度（采样点数）。失败时返回 None。"""
    x = y - y.mean()
    n = len(x)
    nfft = 1 << int(np.ceil(np.log2(2 * n)))
    spec = np.fft.rfft(x, nfft)
    ac = np.fft.irfft(spec * np.conj(spec))[: n // 2]
    ac = ac / ac[0]

    # 在 min_lag 之后找第一个明显的局部极大（且高于最大值的一半）
    peaks = np.where((ac[1:-1] > ac[:-2]) & (ac[1:-1] >= ac[2:]))[0] + 1
    peaks = peaks[peaks >= min_lag]
    if len(peaks) == 0:
        return None
    best = peaks[np.argmax(ac[peaks])]
    return int(best)


def estimate_phase(seg_matrix, window):
    """跨周期折叠局部幅度，返回幅度最小的相位（周期起点）。"""
    rng = np.array([local_amplitude(row, window) for row in seg_matrix])
    folded = rng.mean(axis=0)
    return int(np.argmin(folded)), folded


def estimate_edge_phase(seg_matrix):
    """跨周期折叠边沿强度，返回最强跳变所在的相位。

    每个周期 PWM 由目标幅度切回 0 时会出现一个固定位置的跳变，
    这个位置就是 PWM=0 段的起点。
    """
    extended = np.c_[seg_matrix, seg_matrix[:, :1]]   # 周期边界处环形求差分
    d = np.abs(np.diff(extended, axis=1))
    folded = d.mean(axis=0)
    return int(np.argmax(folded)), folded


def main():
    parser = argparse.ArgumentParser(description="按周期提取并对齐 Ib 波形")
    parser.add_argument("csv", nargs="?", default="period_2s_1Hz_16qam.csv")
    parser.add_argument("--column", default="Ib", help="要处理的列（默认 Ib）")
    parser.add_argument("--fs", type=float, default=1000.0,
                        help="采样率 Hz，仅用于时间轴（默认 1000）")
    parser.add_argument("--period-samples", type=int, default=0,
                        help="周期长度（采样点），0 = 自动检测")
    parser.add_argument("--window", type=int, default=0,
                        help="计算局部幅度的窗口（采样点），0 = 周期的 1/5")
    parser.add_argument("--save-csv", action="store_true", help="保存对齐后的周期数据")
    parser.add_argument("--out-prefix", default=None, help="输出文件名前缀")
    parser.add_argument("--dpi", type=int, default=150)
    parser.add_argument("--align", choices=["min", "edge"], default="min",
                        help="对齐依据：min=幅度最小处（默认），edge=PWM 回 0 的跳变边沿")
    parser.add_argument("--no-show", action="store_true")
    args = parser.parse_args()

    if args.no_show:
        matplotlib.use("Agg")

    df = pd.read_csv(args.csv)
    if args.column not in df.columns:
        raise KeyError(f"CSV 中没有列 {args.column}，可用列: {list(df.columns)}")
    y = df[args.column].to_numpy(float)
    fs = args.fs

    # 1) 周期长度
    period = args.period_samples
    if period <= 0:
        detected = detect_period_samples(y)
        if detected is None:
            raise RuntimeError("无法自动检测周期，请用 --period-samples 指定")
        period = detected
        print(f"[INFO] 自动检测周期 = {period} 采样点 ({period/fs:.3f} s)")

    # 2) 先按固定网格切分，用于估计对齐相位
    n_periods = len(y) // period
    if n_periods < 2:
        raise RuntimeError("数据长度不足两个周期")
    grid = y[: n_periods * period].reshape(n_periods, period)

    window = args.window if args.window > 0 else max(10, period // 5)
    if args.align == "min":
        phase, folded = estimate_phase(grid, window)
        metric_label = "折叠平均局部幅度（滑动标准差）"
        print(f"[INFO] 最小幅度相位 = {phase} 采样点 ({phase/fs:.4f} s)，"
              f"共 {n_periods} 个周期")
    else:
        phase, folded = estimate_edge_phase(grid)
        metric_label = "折叠平均边沿强度 |Δ|"
        print(f"[INFO] 周期跳变边沿相位 = {phase} 采样点 ({phase/fs:.4f} s)，"
              f"共 {n_periods} 个周期")

    # 3) 按相位切分对齐后的周期
    segments = np.array([
        y[phase + k * period: phase + (k + 1) * period]
        for k in range((len(y) - phase) // period)
    ])
    t_in = np.arange(period) / fs   # 周期内时间
    t_all = np.arange(len(y)) / fs

    prefix = args.out_prefix or args.csv.rsplit(".", 1)[0]

    # --- 图 1：原信号 + 对齐点 ---
    fig, ax = plt.subplots(figsize=(12, 3.5), facecolor=SURFACE)
    ax.plot(t_all, y, color=BLUE, linewidth=0.7, label=args.column)
    starts = (phase + np.arange(len(segments)) * period) / fs
    start_label = "周期起点（幅度最小处）" if args.align == "min" else "周期起点（PWM 回 0 边沿）"
    for i, s in enumerate(starts):
        ax.axvline(s, color=RED, linewidth=0.6, alpha=0.6,
                   label=start_label if i == 0 else None)
    ax.set_xlabel("时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_period_starts.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 图 2：对齐后叠加 + 均值 ---
    fig, ax = plt.subplots(figsize=(12, 4.5), facecolor=SURFACE)
    ax.plot(t_in, segments.T, color=BLUE, linewidth=0.5, alpha=0.25)
    ax.plot(t_in, segments.mean(axis=0), color=RED, linewidth=1.8,
            label=f"均值（{len(segments)} 个周期）")
    std = segments.std(axis=0)
    mean = segments.mean(axis=0)
    ax.fill_between(t_in, mean - std, mean + std, color=RED, alpha=0.12,
                    linewidth=0, label="±1σ")
    ax.set_xlabel("周期内时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel(args.column, color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_periods_overlay.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 图 3：周期堆叠图（每行一个周期） ---
    fig, ax = plt.subplots(figsize=(12, 6), facecolor=SURFACE)
    vmin, vmax = np.percentile(segments, [2, 98])
    im = ax.imshow(segments, aspect="auto", cmap="viridis", vmin=vmin, vmax=vmax,
                   extent=[t_in[0], t_in[-1], len(segments), 0])
    ax.set_xlabel("周期内时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel("周期序号", color=INK_SECONDARY)
    ax.set_title(f"{args.column} 周期堆叠", color=INK_PRIMARY)
    fig.colorbar(im, ax=ax, label=args.column)
    fig.tight_layout()
    fig.savefig(f"{prefix}_periods_stack.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 图 4：诊断 —— 折叠后的局部幅度 ---
    fig, ax = plt.subplots(figsize=(12, 3), facecolor=SURFACE)
    ax.plot(t_in, folded, color=BLUE, linewidth=1.2, label=metric_label)
    ax.axvline(phase / fs, color=RED, linewidth=1.0, linestyle="--",
               label=f"对齐点 {phase} 采样点")
    ax.set_xlabel("周期内时间 (s)", color=INK_SECONDARY)
    ax.set_ylabel("峰峰值", color=INK_SECONDARY)
    ax.grid(True, color=GRID, linewidth=0.6, alpha=0.6)
    ax.legend(loc="upper right", frameon=False, fontsize=9)
    ax.set_facecolor(SURFACE)
    fig.tight_layout()
    fig.savefig(f"{prefix}_align_diagnostic.png", dpi=args.dpi,
                facecolor=SURFACE, bbox_inches="tight")

    # --- 可选：保存对齐后的周期数据 ---
    if args.save_csv:
        cols = [f"{args.column}_t{k}" for k in range(period)]
        out = pd.DataFrame(segments, columns=cols)
        out.insert(0, "period", np.arange(len(segments)))
        path = f"{prefix}_periods.csv"
        out.to_csv(path, index=False)
        print(f"[INFO] 已保存对齐后的周期数据: {path}")

    print(f"[INFO] 图片已保存，前缀: {prefix}_*.png")
    if not args.no_show:
        plt.show()


if __name__ == "__main__":
    main()
