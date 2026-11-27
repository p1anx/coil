"""按 gap 段估计并去除直流。

信号结构：每个周期（默认 2 s）开头是一段幅度为 0 的 gap，
到达相位对应的时间点后才切换到 QAM 目标幅度。
gap 段是"已知零场"区间，用它估计直流比用全局均值更可靠：
高幅度段的非对称、载波残余都不会把估计拉偏。

默认 gap 窗取每周期 [20, 45) ms：
- 起点 20 ms：避开周期边界的切换瞬态（数据第 0 个采样点常有尖峰）；
- 终点 45 ms：早于标准星座最早相位 0.0512 × 1000 ms ≈ 51 ms。

提供的函数：
    gap_dc_per_period()  每个周期的 gap 直流
    robust_global_dc()   用中位数 + MAD 得到全局直流并剔除离群周期
    dc_baseline()        把周期直流展开成逐采样点基线
    remove_dc_gap()      一步完成：返回去直流后的信号
"""

import numpy as np


def gap_dc_per_period(y, fs=500.0, period_ms=2000.0,
                      gap_start_ms=20.0, gap_end_ms=45.0, phi0=0):
    """返回每个周期的 gap 直流（中位数）；不足一个完整窗口的周期为 NaN。"""
    y = np.asarray(y, float)
    P = int(round(period_ms * fs / 1000.0))
    i0 = int(round(gap_start_ms * fs / 1000.0))
    i1 = int(round(gap_end_ms * fs / 1000.0))
    if P <= 0:
        raise ValueError(f"周期不合法: period_ms={period_ms}, fs={fs}")
    if i1 <= i0:
        raise ValueError(f"gap 窗口不合法: [{gap_start_ms}, {gap_end_ms}) ms")
    if i1 > P:
        raise ValueError("gap 窗口超出了周期长度")

    phi0 = int(phi0) % P
    n = max(0, (len(y) - phi0) // P)
    dc = np.full(n, np.nan)
    for k in range(n):
        b = phi0 + k * P
        seg = y[b + i0:b + i1]
        if len(seg) == (i1 - i0):
            dc[k] = float(np.median(seg))
    return dc


def robust_global_dc(dc, k_sigma=5.0):
    """用中位数 + MAD 估计全局直流，返回 (全局直流, 保留掩码)。"""
    dc = np.asarray(dc, float)
    v = dc[np.isfinite(dc)]
    if len(v) == 0:
        return float("nan"), np.zeros(len(dc), dtype=bool)

    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med)))
    sigma = 1.4826 * mad if mad > 0 else float(np.std(v))
    if sigma > 0:
        good = np.isfinite(dc) & (np.abs(dc - med) <= k_sigma * sigma)
    else:
        good = np.isfinite(dc)
    if good.any():
        med = float(np.median(dc[good]))
    return med, good


def dc_baseline(dc, mode, n_samples, fs=500.0, period_ms=2000.0, phi0=0):
    """把每周期直流展开成逐采样点基线。

    mode:
        global     所有采样点减同一个全局直流（默认，连续、不引入台阶）
        per-period 每个周期减自己的 gap 直流（分段常数）
        interp     周期中心处的直流线性插值到全部采样点
    """
    dc = np.asarray(dc, float)
    P = int(round(period_ms * fs / 1000.0))
    n = len(dc)
    if n == 0 or P <= 0:
        return np.zeros(n_samples)

    v = float(np.nanmedian(dc))
    global_dc = v if np.isfinite(v) else 0.0

    if mode == "global":
        return np.full(n_samples, global_dc)

    if mode == "per-period":
        base = np.full(n_samples, global_dc)
        for k in range(n):
            if not np.isfinite(dc[k]):
                continue
            b = phi0 + k * P
            e = min(b + P, n_samples)
            if b < n_samples:
                base[b:e] = dc[k]
        return base

    if mode == "interp":
        ok = np.isfinite(dc)
        if not ok.any():
            return np.zeros(n_samples)
        centers = phi0 + (np.arange(n) + 0.5) * P
        x = np.arange(n_samples)
        return np.interp(x, centers[ok], dc[ok])

    raise ValueError(f"未知 mode: {mode}（可选 global / per-period / interp）")


def remove_dc_gap(y, mode="global", fs=500.0, period_ms=2000.0, phi0=0,
                  gap_start_ms=20.0, gap_end_ms=45.0):
    """按 gap 段去直流，返回 (y_dc, 每周期直流, 逐点基线)。"""
    y = np.asarray(y, float)
    dc = gap_dc_per_period(y, fs=fs, period_ms=period_ms, phi0=phi0,
                           gap_start_ms=gap_start_ms, gap_end_ms=gap_end_ms)
    base = dc_baseline(dc, mode, len(y), fs=fs, period_ms=period_ms, phi0=phi0)
    return y - base, dc, base
