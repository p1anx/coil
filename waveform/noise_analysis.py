#!/usr/bin/env python3
"""两个 CSV 的 Ib 噪声分析。

做法：
  1. 去掉开头的无效直线段；
  2. 用中值滤波后的电平切出高/低平台，边沿附近 ±40 点不计入统计；
  3. 每个平台统计：电平、总噪声 σ、纹波 σ、宽带噪声 σ、纹波周期、峰峰值；
  4. 纹波功率用 Welch 谱在基频各次谐波处积分得到，剩下的算宽带噪声。

    python noise_analysis.py                       # 默认 线圈 vs 线圈+滑环
    python noise_analysis.py a.csv b.csv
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


def _split_plateaus(y: np.ndarray, guard: int = 40) -> tuple[np.ndarray, np.ndarray]:
    """按中值滤波后的电平切出高/低平台，去掉边沿附近 guard 点。"""
    mid = (np.percentile(y, 95) + np.percentile(y, 5)) / 2
    smoothed = signal.medfilt(y, 31)  # 先滤掉纹波，避免把纹波当成边沿
    state = (smoothed > mid).astype(int)
    crossings = np.flatnonzero(np.diff(state) != 0)
    mask = np.ones(len(y), dtype=bool)
    for c in crossings:
        mask[max(0, c - guard):c + guard] = False
    return y[mask & (state == 1)], y[mask & (state == 0)]


def _noise_metrics(seg: np.ndarray, fs: float = 1.0, nperseg: int = 2048,
                   harmonics: int = 7) -> dict:
    """单个平台的噪声指标：σ_total / σ_ripple / σ_broadband / 纹波频率。"""
    x = seg - np.median(seg)
    freqs, psd = signal.welch(x, fs=fs, nperseg=min(nperseg, len(x)))
    df = freqs[1] - freqs[0]

    f0 = freqs[np.argmax(psd[1:]) + 1]  # 最强的周期分量（避开直流）
    comb_power = 0.0
    for k in range(1, harmonics + 1):
        fk = k * f0
        if fk >= freqs[-1]:
            break
        comb_power += psd[np.abs(freqs - fk) < 4 * df].sum() * df

    total_var = x.var()
    # 底噪谱密度：离所有纹波谐波都超过 0.01 cycles/sample 的频点中位数
    harm = f0 * np.arange(1, harmonics + 1)
    dist = np.min(np.abs(freqs[:, None] - harm[None, :]), axis=1)
    floor = np.median(psd[(dist > 0.01 * fs) & (freqs > 0.005 * fs)])

    return {
        "n": len(x),
        "level": float(np.median(seg)),
        "sigma": float(np.sqrt(total_var)),
        "ripple_sigma": float(np.sqrt(comb_power)),
        "broadband_sigma": float(np.sqrt(max(total_var - comb_power, 0.0))),
        "f0": float(f0),                       # 纹波基频 (Hz)
        "period": float(1000 / f0),            # 纹波周期 (ms)
        "floor": float(floor),                 # 底噪谱密度 (单位²/Hz)
        "p2p": float(np.percentile(x, 99.9) - np.percentile(x, 0.1)),
        "psd": (freqs, psd),
    }


def analyze(path: str | Path, column: str = "Ib", fs: float = 1.0) -> dict:
    """读一个文件，返回整体 + 高/低平台的噪声指标。"""
    path = Path(path)
    y = _load_csv(path)[column].to_numpy()
    start = _trim_leading_flat(y)
    y = y[start:]
    high, low = _split_plateaus(y)
    res = {"path": path, "trimmed": start, "fs": fs,
           "high": _noise_metrics(high, fs=fs), "low": _noise_metrics(low, fs=fs)}

    # 方波幅值 = 高电平 - 低电平；整体噪声按两个平台方差平均
    amp = res["high"]["level"] - res["low"]["level"]
    var_total = (res["high"]["sigma"] ** 2 + res["low"]["sigma"] ** 2) / 2
    var_broad = (res["high"]["broadband_sigma"] ** 2 + res["low"]["broadband_sigma"] ** 2) / 2
    amp_rms = abs(amp) / 2 / np.sqrt(2)  # 方波有效值
    res["amp"] = amp
    res["snr_total_db"] = 20 * np.log10(amp_rms / np.sqrt(var_total))
    res["snr_broadband_db"] = 20 * np.log10(amp_rms / np.sqrt(var_broad))
    return res


def print_table(results: list[dict]) -> None:
    print(f"\n{'文件':<22}{'平台':<6}{'电平':>9}{'σ_total':>10}{'σ_纹波':>10}"
          f"{'σ_宽带':>10}{'纹波频率':>11}{'纹波周期':>11}")
    for r in results:
        for name, key in (("高", "high"), ("低", "low")):
            m = r[key]
            print(f"{r['path'].name:<22}{name:<6}{m['level']:>9.4f}{m['sigma']:>10.4f}"
                  f"{m['ripple_sigma']:>10.4f}{m['broadband_sigma']:>10.4f}"
                  f"{m['f0']:>9.1f}Hz{m['period']:>9.1f}ms")
    print()
    for r in results:
        print(f"{r['path'].name}: 方波幅值 {r['amp']:.3f}，"
              f"SNR(含纹波) {r['snr_total_db']:.1f} dB，"
              f"SNR(仅宽带) {r['snr_broadband_db']:.1f} dB")


def plot_analysis(results: list[dict], labels: list[str],
                  out_path: Path, zoom: int = 1500) -> Path:
    """左：时域局部放大；右：平台噪声功率谱。"""
    fig, (ax_t, ax_f) = plt.subplots(1, 2, figsize=(13, 4.8), dpi=150)

    for i, r in enumerate(results):
        y = _load_csv(r["path"])["Ib"].to_numpy()[r["trimmed"]:]
        c = SERIES_COLORS[i % len(SERIES_COLORS)]
        ax_t.plot(np.arange(zoom), y[3000:3000 + zoom], linewidth=0.9,
                  color=c, label=labels[i])

        for key, ls, lvl in (("high", "-", "高电平"), ("low", "--", "低电平")):
            fr, psd = r[key]["psd"]
            ax_f.semilogy(fr[1:], psd[1:], ls, color=c, linewidth=1.1,
                          label=f"{labels[i]} {lvl}")

    ax_t.set_xlabel("Sample index", color=TEXT_SECONDARY, fontsize=10)
    ax_t.set_ylabel("Ib", color=TEXT_SECONDARY, fontsize=10)
    ax_t.legend(loc="lower left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=9,
                ncol=4, labelcolor=TEXT_PRIMARY, borderaxespad=0,
                handlelength=1.6, columnspacing=1.6)

    ax_f.set_xlabel("Frequency (Hz)", color=TEXT_SECONDARY, fontsize=10)
    ax_f.set_ylabel("PSD", color=TEXT_SECONDARY, fontsize=10)
    ax_f.set_xlim(0, results[0]["fs"] / 2)
    ax_f.legend(loc="lower left", bbox_to_anchor=(0, 1.0), frameon=False, fontsize=9,
                ncol=4, labelcolor=TEXT_PRIMARY, borderaxespad=0,
                handlelength=1.6, columnspacing=1.6)

    for ax in (ax_t, ax_f):
        ax.grid(True, color=GRID_COLOR, linewidth=0.7)
        ax.set_axisbelow(True)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID_COLOR)
        ax.tick_params(colors=TEXT_SECONDARY, labelsize=9)
        ax.margins(x=0)

    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path, facecolor="white", bbox_inches="tight", pad_inches=0.12)
    plt.close(fig)
    return out_path


def main() -> None:
    parser = argparse.ArgumentParser(description="两个 CSV 的 Ib 噪声分析")
    parser.add_argument("file_a", nargs="?", default=HERE / "vofa+_coil_1v.csv")
    parser.add_argument("file_b", nargs="?", default=HERE / "vofa+_slip_ring.csv")
    parser.add_argument("--column", default="Ib")
    parser.add_argument("--fs", type=float, default=500.0,
                        help="采样率 Hz，默认 500（本项目采集率）")
    parser.add_argument("--label-a", default="线圈")
    parser.add_argument("--label-b", default="线圈+滑环")
    parser.add_argument("-o", "--out", default=None, help="输出 PNG 路径")
    args = parser.parse_args()

    results = [analyze(args.file_a, args.column, fs=args.fs),
               analyze(args.file_b, args.column, fs=args.fs)]
    print_table(results)

    out = Path(args.out) if args.out else (
        HERE / "plots" / f"noise_analysis_{Path(args.file_a).stem}_vs_{Path(args.file_b).stem}.png")
    png = plot_analysis(results, [args.label_a, args.label_b], out)
    print(f"\n[完成] {png}")


if __name__ == "__main__":
    main()
