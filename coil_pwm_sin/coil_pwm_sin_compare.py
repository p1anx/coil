#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""线圈功耗理论对比：正弦驱动 vs PWM 驱动

比较口径：三种驱动都锁定"基波电流幅值相同"（即输出力/磁通相同），
其余条件（同一线圈、同一温度、同一母线）保持不变，只比较损耗差异。

三种场景
--------
A  正弦电流          I = Î·sin(ωt)                      （线性功放或理想滤波逆变）
B  高频闭环 PWM 电流 正弦基波 + f_sw 三角纹波             （电流环 PWM，载频 f_sw）
C  低频方波电压 PWM   ±V 方波直接加在线圈上（频率 = f0）   （最"粗"的 PWM 驱动）

模型与假设（重点）
------------------
1. 线圈为无铁芯线圈，只计铜损 P_cu = Σ 0.5·I_n²·R_ac(f_n)。
   有铁芯时另需叠加铁损；PWM 的铁损通常比铜损增量更大，脚本未含此项，
   结论里单独说明。
2. 交流电阻 R_ac(f) 用 Dowell 近似（一层解析解 + 多层邻近项）：
       单层     F1 = ξ(sinh2ξ+sin2ξ)/(cosh2ξ−cos2ξ)
       邻近项   F2 = (2/3)(m²−1)·ξ(sinhξ−sinξ)/(coshξ+cosξ)
       低频极限 F = 1 + (5m²−1)/45·ξ⁴ ,  ξ = d_wire/δ(f)·√(fill)
   有实测数据时可直接替换 R_ac 的返回值。
3. 正弦 / PWM 的基波电流幅值相同，均为 I_pk。
4. 驱动器：A 用 Class-B 线性功放，B/C 用 Class-D，效率/导通电阻见参数。

运行：python3 coil_pwm_sin_compare.py
输出：控制台报告 + results_summary.csv + results_sweep.csv + chart.svg
"""

import csv
import math
import os
import unicodedata

MU0 = 4e-7 * math.pi
RHO_CU20 = 1.72e-8          # 铜电阻率 @20°C
ALPHA_CU = 3.93e-3          # 铜温度系数 1/K

# 统一工况参数（改这里即可换成你的线圈，make_figures.py 也读这份）
PARAMS = dict(
    name="示例线圈（无铁芯，3 mH）",
    R_dc20=2.0,          # Ω @20°C
    L=3.0e-3,            # H
    N=186,               # 匝数
    wire_d=0.35e-3,      # 裸铜直径 m
    layers=4,            # 绕组层数（决定邻近效应）
    fill=0.85,           # 层内填充系数
    T_op=40.0,           # 比较温度 °C
    f0=100.0,            # 基波频率 Hz
    I_pk=1.0,            # 基波峰值 A
    f_sw=20_000.0,       # PWM 载频 Hz
    ripple_pp=0.20,      # 纹波峰峰值 / 基波峰值
)


def make_coil(p=None):
    p = p or PARAMS
    return Coil(p["name"], p["R_dc20"], p["L"], p["N"],
                p["wire_d"], p["layers"], p["fill"], p["T_op"])


# ----------------------------------------------------------------------------
# 线圈模型
# ----------------------------------------------------------------------------
class Coil:
    """集中参数线圈：R_dc、L 恒定，R_ac 随频率上升。"""

    def __init__(self, name, R_dc20, L, N, wire_d, layers, fill=0.85, T_op=40.0):
        self.name = name
        self.R_dc20 = R_dc20        # 20°C 直流电阻 [Ω]
        self.L = L                  # 电感 [H]
        self.N = N                  # 匝数
        self.wire_d = wire_d        # 漆包线裸铜直径 [m]
        self.layers = layers        # 绕组层数（邻近效应强度）
        self.fill = fill            # 层内填充系数
        self.T_op = T_op            # 比较时的线圈温度 [°C]

    def R_dc(self):
        return self.R_dc20 * (1.0 + ALPHA_CU * (self.T_op - 20.0))

    @staticmethod
    def skin_depth(f):
        """铜的透入深度 δ = sqrt(ρ/(π f μ0))"""
        return math.sqrt(RHO_CU20 / (math.pi * f * MU0))

    def R_ac(self, f):
        """Dowell 一层解 + 邻近项，低频时退化为 1 + (5m²−1)/45·ξ⁴"""
        if f <= 0:
            return self.R_dc()
        delta = self.skin_depth(f)
        xi = self.wire_d / delta * math.sqrt(self.fill)
        # 单层（集肤/自身涡流）
        f1 = xi * (math.sinh(2 * xi) + math.sin(2 * xi)) / \
             (math.cosh(2 * xi) - math.cos(2 * xi))
        # 多层邻近效应
        f2 = (2.0 / 3.0) * (self.layers ** 2 - 1.0) * xi * \
             (math.sinh(xi) - math.sin(xi)) / (math.cosh(xi) + math.cos(xi))
        return self.R_dc() * max(f1 + f2, 1.0)

    def Z(self, f):
        return complex(self.R_ac(f), 2 * math.pi * f * self.L)


# ----------------------------------------------------------------------------
# 电流谱：返回 [(频率 Hz, 峰值幅度 A), ...]
# ----------------------------------------------------------------------------
def spec_sine(f0, I_pk):
    """A：理想正弦"""
    return [(f0, I_pk)]


def spec_pwm_current(f0, I_pk, f_sw, ripple_pp_ratio, kmax=7):
    """B：正弦基波 + 载频三角纹波

    三角波（峰峰 ΔI）的第 k 次谐波（k 为奇数）峰值幅度：
        I_k = (8/π²)·(ΔI/2)/k²
    只保留前几个奇次；k=1 占纹波能量约 81%，k>=5 已可忽略。
    """
    spec = [(f0, I_pk)]
    di = ripple_pp_ratio * I_pk
    for k in range(1, kmax + 1, 2):
        amp = (8.0 / math.pi ** 2) * (di / 2.0) / (k * k)
        if amp < 1e-5 * I_pk:
            break
        spec.append((k * f_sw, amp))
    return spec


def spec_square_voltage(coil, f0, I_pk, nmax=39):
    """C：±V 方波电压（奇数谐波），缩放到基波电流 = I_pk

    方波电压谱：V_n = 4V/(nπ)  (n 奇)
    电流：      I_n = V_n/|Z(n·f0)|
    缩放 V，使 I_1 = I_pk → 等价于"同样的出力"。
    """
    z1 = abs(coil.Z(f0))
    v_scale = z1 * I_pk / (4.0 / math.pi)      # 方波幅度 V
    spec = []
    for n in range(1, nmax + 1, 2):
        vn = 4.0 * v_scale / (n * math.pi)
        zn = abs(coil.Z(n * f0))
        spec.append((n * f0, vn / zn))
    return spec


# ----------------------------------------------------------------------------
# 损耗计算
# ----------------------------------------------------------------------------
def copper_loss(coil, spec):
    """P_cu = Σ 0.5·I_n²·R_ac(f_n)"""
    return sum(0.5 * a * a * coil.R_ac(f) for f, a in spec)


def i_rms(spec):
    return math.sqrt(sum(0.5 * a * a for _, a in spec))


def i_peak(spec):
    # 峰值不必严格：取基波与谐波在同相位叠加的上界
    return sum(a for _, a in spec)


def thd_i(spec):
    fund = spec[0][1]
    rest = math.sqrt(sum(a * a for f, a in spec if f > spec[0][0] * 1.5))
    return rest / fund


def driver_linear(p_out, i_pk, v_load_pk, headroom=1.25, quiescent=0.25):
    """Class-B/AB 线性功放耗散：母线功率 − 输出功率 + 静态功耗"""
    v_rail = headroom * v_load_pk
    p_supply = (2.0 / math.pi) * v_rail * i_pk
    return max(p_supply - p_out, 0.0) + quiescent


def driver_class_d(p_out, i_rms_val, eta=0.92, rds_on=0.05, n_fet=2, gate=0.02):
    """Class-D：转换损耗 + 导通损耗 + 栅极驱动"""
    p_conv = p_out * (1.0 / eta - 1.0)
    p_cond = i_rms_val ** 2 * rds_on * n_fet
    return p_conv + p_cond + gate


# ----------------------------------------------------------------------------
# 报告排版
# ----------------------------------------------------------------------------
def dwidth(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def ljust(s, width):
    return s + " " * max(width - dwidth(s), 0)


def rjust(s, width):
    return " " * max(width - dwidth(s), 0) + s


def print_table(headers, rows, align=">"):
    widths = []
    for i, h in enumerate(headers):
        w = max([dwidth(h)] + [dwidth(str(r[i])) for r in rows]) + 2
        widths.append(w)
    print("".join(ljust(h, w) if i == 0 else (ljust(h, w) if align == "<" else rjust(h, w))
                  for i, (h, w) in enumerate(zip(headers, widths))))
    print("-" * sum(widths))
    for r in rows:
        cells = []
        for i, (c, w) in enumerate(zip(r, widths)):
            cells.append(ljust(str(c), w) if i == 0 else rjust(str(c), w))
        print("".join(cells))


# ----------------------------------------------------------------------------
# 主流程
# ----------------------------------------------------------------------------
def main():
    # ---------------- 参数 ----------------
    coil = make_coil()
    f0 = PARAMS["f0"]                # 基波频率 Hz
    I_pk = PARAMS["I_pk"]            # 基波峰值电流 A
    f_sw = PARAMS["f_sw"]            # PWM 载频 Hz
    ripple_pp = PARAMS["ripple_pp"]  # 纹波峰峰值 / 基波峰值

    R_dc = coil.R_dc()
    V_pk = abs(coil.Z(f0)) * I_pk
    P_out = 0.5 * I_pk ** 2 * R_dc     # 基波铜损（= 有用功率）

    print("=" * 78)
    print(" 线圈功耗理论对比：正弦 vs PWM")
    print("=" * 78)
    print(f"线圈：{coil.name}  R_dc(40°C)={R_dc:.3f} Ω  L={coil.L*1e3:.1f} mH  "
          f"ωL/R={2*math.pi*f0*coil.L/R_dc:.2f}")
    print(f"工况：f0={f0:.0f} Hz  基波峰值={I_pk:.2f} A (RMS {I_pk/math.sqrt(2):.3f} A)  "
          f"载频={f_sw/1000:.0f} kHz  纹波={ripple_pp*100:.0f}% pp")
    print(f"      端电压峰值 |Z(f0)|·Î = {V_pk:.3f} V   基波铜损 P0 = {P_out:.3f} W")

    # ---------------- 三种场景 ----------------
    spec_A = spec_sine(f0, I_pk)
    spec_B = spec_pwm_current(f0, I_pk, f_sw, ripple_pp)
    spec_C = spec_square_voltage(coil, f0, I_pk)

    results = []
    for key, label, spec, is_linear in (
        ("A", "正弦电流", spec_A, True),
        ("B", f"PWM 电流({f_sw/1000:.0f}kHz)", spec_B, False),
        ("C", "方波 PWM(100Hz)", spec_C, False),
    ):
        p_cu = copper_loss(coil, spec)
        rms = i_rms(spec)
        thd = thd_i(spec)
        pk = i_peak(spec)
        # 驱动器：输出功率 = 线圈总损耗（驱动器看到的就是这份负载）
        if is_linear:
            p_drv = driver_linear(p_cu, pk, V_pk)
        else:
            p_drv = driver_class_d(p_cu, rms)
        results.append(dict(key=key, label=label, p_cu=p_cu, thd=thd, rms=rms,
                            pk=pk, p_drv=p_drv, p_tot=p_cu + p_drv))

    print("\n[损耗分解]")
    print_table(
        ["场景", "铜损 P_cu(W)", "vs正弦", "电流THD(%)", "I_rms(A)", "I_pk(A)",
         "驱动器(W)", "系统总(W)"],
        [[r["label"],
          f"{r['p_cu']:.4f}",
          f"{(r['p_cu']/results[0]['p_cu']-1)*100:+.2f}%",
          f"{r['thd']*100:.2f}",
          f"{r['rms']:.4f}",
          f"{r['pk']:.4f}",
          f"{r['p_drv']:.4f}",
          f"{r['p_tot']:.4f}"] for r in results],
        align="<")

    # ---------------- 交流电阻随频率 ----------------
    print("\n[交流电阻 R_ac(f) / R_dc]")
    freqs = [100, 300, 500, 1e3, 2e3, 5e3, 10e3, 20e3, 40e3, 60e3]
    rows = []
    for f in freqs:
        rows.append([f"{f:,.0f}", f"{coil.skin_depth(f)*1e3:.3f}", f"{coil.R_ac(f)/R_dc:.3f}",
                     f"{coil.R_ac(f):.3f}"])
    print_table(["频率(Hz)", "δ(mm)", "R_ac/R_dc", "R_ac(Ω)"], rows, align="<")

    # ---------------- 灵敏度 1：纹波比 ----------------
    print(f"\n[灵敏度 · 载频 {f_sw/1000:.0f} kHz 下的纹波比]（仅看 B 相对正弦的铜损增量）")
    rows = []
    for rp in (0.05, 0.10, 0.20, 0.30, 0.50, 0.80):
        sp = spec_pwm_current(f0, I_pk, f_sw, rp)
        p = copper_loss(coil, sp)
        rows.append([f"{rp*100:.0f}%", f"{p:.4f}", f"{(p/results[0]['p_cu']-1)*100:+.2f}%",
                     f"{i_rms(sp):.4f}"])
    print_table(["纹波(pp)", "铜损(W)", "vs正弦", "I_rms(A)"], rows, align="<")

    # ---------------- 灵敏度 2：电感 vs 方波谐波 ----------------
    print("\n[灵敏度 · 方波 PWM(100 Hz) 的铜损增量 vs 线圈电感]（R_dc 固定，只看谐波能否被 L 挡住）")
    rows = []
    sweep = []
    for L_mH in (0.05, 0.1, 0.3, 0.5, 1.0, 2.0, 3.0, 5.0, 10.0):
        c = Coil(coil.name, coil.R_dc20, L_mH * 1e-3, coil.N, coil.wire_d,
                 coil.layers, coil.fill, coil.T_op)
        s_sin = spec_sine(f0, I_pk)
        s_sq = spec_square_voltage(c, f0, I_pk)
        p_sin = copper_loss(c, s_sin)
        p_sq = copper_loss(c, s_sq)
        rows.append([f"{L_mH:.2f}", f"{2*math.pi*f0*L_mH*1e-3:.2f}", f"{p_sin:.4f}",
                     f"{p_sq:.4f}", f"{(p_sq/p_sin-1)*100:+.2f}%",
                     f"{thd_i(s_sq)*100:.1f}"])
        sweep.append((L_mH, (p_sq / p_sin - 1) * 100, thd_i(s_sq) * 100))
    print_table(["L(mH)", "ωL/R", "正弦(W)", "方波(W)", "增量", "THD(%)"], rows, align="<")

    # ---------------- 结论 ----------------
    a, b, cc = results
    print("\n" + "=" * 78)
    print(" 结论")
    print("=" * 78)
    print(f"1) 线圈本体：PWM 电流比正弦高 {(b['p_cu']/a['p_cu']-1)*100:.2f}%，"
          f"方波 PWM 高 {(cc['p_cu']/a['p_cu']-1)*100:.2f}%。")
    print(f"2) 驱动器：线性 {(a['p_drv']):.2f} W vs Class-D {(b['p_drv']):.2f} W，"
          f"差 {a['p_drv']/b['p_drv']:.1f} 倍。")
    print(f"3) 系统总功耗：正弦+线性 {a['p_tot']:.2f} W，PWM+Class-D {b['p_tot']:.2f} W，"
          f"PWM 反而省 {(1-b['p_tot']/a['p_tot'])*100:.0f}%。")
    print("4) 有铁芯时 PWM 的铁损增量通常大于铜损增量，结论要按实测复核。")

    # ---------------- 落盘 ----------------
    out_dir = os.path.dirname(os.path.abspath(__file__))
    csv_path = os.path.join(out_dir, "results_summary.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["场景", "铜损W", "相对正弦%", "电流THD%", "Irms_A", "Ipk_A",
                    "驱动器W", "系统总W"])
        for r in results:
            w.writerow([r["label"], f"{r['p_cu']:.5f}",
                        f"{(r['p_cu']/a['p_cu']-1)*100:.3f}", f"{r['thd']*100:.2f}",
                        f"{r['rms']:.5f}", f"{r['pk']:.5f}",
                        f"{r['p_drv']:.5f}", f"{r['p_tot']:.5f}"])

    sweep_path = os.path.join(out_dir, "results_sweep.csv")
    with open(sweep_path, "w", newline="", encoding="utf-8-sig") as fh:
        w = csv.writer(fh)
        w.writerow(["L_mH", "方波相对正弦铜损增量%", "方波电流THD%"])
        for L_mH, extra, thd in sweep:
            w.writerow([f"{L_mH}", f"{extra:.3f}", f"{thd:.2f}"])

    write_svg(os.path.join(out_dir, "chart.svg"), results, sweep)
    print(f"\n已输出：{csv_path}")
    print(f"        {sweep_path}")


def write_svg(path, results, sweep):
    """纯标准库画对比图（无需 matplotlib）：左图三场景功率，右图方波增量 vs 电感"""
    W, H = 1180, 520
    top, plot_h = 96, 330

    # ---- 左图：分组柱状 ----
    left1, plot_w1 = 92, 500
    vmax = math.ceil(max(r["p_tot"] for r in results) / 0.5) * 0.5
    y1 = lambda v: top + plot_h - v / vmax * plot_h

    # ---- 右图：折线 ----
    left2, plot_w2 = 740, 380
    l_min, l_max = 0.05, 10.0
    ymax2 = math.ceil(max(s[1] for s in sweep) / 5) * 5
    x2 = lambda L: left2 + (math.log10(L) - math.log10(l_min)) / \
        (math.log10(l_max) - math.log10(l_min)) * plot_w2
    y2 = lambda v: top + plot_h - v / ymax2 * plot_h

    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" '
             f'viewBox="0 0 {W} {H}" font-family="Noto Sans CJK SC, Noto Sans CJK JP, sans-serif">',
             f'<rect width="{W}" height="{H}" fill="#ffffff"/>',
             f'<text x="{left1}" y="46" font-size="22" fill="#1f2937">'
             f'线圈功耗对比：正弦 vs PWM（同一线圈、等基波电流）</text>',
             f'<text x="{left1}" y="70" font-size="13" fill="#6b7280">'
             f'f0=100 Hz，Î=1.0 A，R_dc=2.16 Ω，L=3 mH，f_sw=20 kHz，纹波 20% pp，无铁芯</text>']

    # 左图网格
    for v in [vmax * i / 6 for i in range(7)]:
        parts.append(f'<line x1="{left1}" y1="{y1(v):.1f}" x2="{left1+plot_w1}" y2="{y1(v):.1f}" '
                     f'stroke="#e5e7eb" stroke-width="1"/>')
        parts.append(f'<text x="{left1-10}" y="{y1(v)+4:.1f}" font-size="12" fill="#9ca3af" '
                     f'text-anchor="end">{v:.1f}</text>')
    parts.append(f'<text x="{left1-46}" y="{top+plot_h/2:.0f}" font-size="13" fill="#6b7280" '
                 f'text-anchor="middle" transform="rotate(-90 {left1-46} {top+plot_h/2:.0f})">功率 (W)</text>')

    group_w = plot_w1 / len(results)
    bar_w = 46
    for gi, r in enumerate(results):
        cx = left1 + group_w * (gi + 0.5)
        p_cu, p_drv = r["p_cu"], r["p_drv"]
        x1 = cx - bar_w
        parts.append(f'<rect x="{x1}" y="{y1(p_cu):.1f}" width="{bar_w-3}" '
                     f'height="{(p_cu/vmax)*plot_h:.1f}" fill="#f97316" rx="2"/>')
        parts.append(f'<rect x="{x1+bar_w}" y="{y1(p_cu+p_drv):.1f}" width="{bar_w-3}" '
                     f'height="{(p_drv/vmax)*plot_h:.1f}" fill="#94a3b8" rx="2"/>')
        parts.append(f'<text x="{cx}" y="{y1(r["p_tot"])-10:.1f}" font-size="13" fill="#111827" '
                     f'text-anchor="middle">{r["p_tot"]:.2f} W</text>')
        parts.append(f'<text x="{cx}" y="{top+plot_h+26}" font-size="13" fill="#1f2937" '
                     f'text-anchor="middle">{r["label"]}</text>')
        parts.append(f'<text x="{cx}" y="{top+plot_h+44}" font-size="11" fill="#6b7280" '
                     f'text-anchor="middle">铜损 {r["p_cu"]:.2f} W</text>')

    # 左图图例
    ly = top + plot_h + 72
    parts.append(f'<rect x="{left1}" y="{ly}" width="12" height="12" fill="#f97316" rx="2"/>')
    parts.append(f'<text x="{left1+18}" y="{ly+11}" font-size="12" fill="#374151">线圈铜损</text>')
    parts.append(f'<rect x="{left1+110}" y="{ly}" width="12" height="12" fill="#94a3b8" rx="2"/>')
    parts.append(f'<text x="{left1+128}" y="{ly+11}" font-size="12" fill="#374151">驱动器损耗</text>')

    # ---- 右图 ----
    parts.append(f'<text x="{left2}" y="70" font-size="13" fill="#1f2937">'
                 f'方波 PWM(100 Hz) 相对正弦的铜损增量</text>')
    for v in [ymax2 * i / 5 for i in range(6)]:
        parts.append(f'<line x1="{left2}" y1="{y2(v):.1f}" x2="{left2+plot_w2}" y2="{y2(v):.1f}" '
                     f'stroke="#e5e7eb" stroke-width="1"/>')
        parts.append(f'<text x="{left2-8}" y="{y2(v)+4:.1f}" font-size="11" fill="#9ca3af" '
                     f'text-anchor="end">{v:.0f}%</text>')
    for L in (0.05, 0.1, 0.3, 1.0, 3.0, 10.0):
        parts.append(f'<line x1="{x2(L):.1f}" y1="{top}" x2="{x2(L):.1f}" y2="{top+plot_h}" '
                     f'stroke="#f3f4f6" stroke-width="1"/>')
        parts.append(f'<text x="{x2(L):.1f}" y="{top+plot_h+20}" font-size="11" fill="#9ca3af" '
                     f'text-anchor="middle">{L:g}</text>')
    parts.append(f'<text x="{left2+plot_w2/2:.0f}" y="{top+plot_h+44}" font-size="12" fill="#6b7280" '
                 f'text-anchor="middle">线圈电感 L (mH，对数刻度)</text>')
    parts.append(f'<text x="{left2-46}" y="{top+plot_h/2:.0f}" font-size="12" fill="#6b7280" '
                 f'text-anchor="middle" transform="rotate(-90 {left2-46} {top+plot_h/2:.0f})">铜损增量</text>')

    pts = " ".join(f"{x2(L):.1f},{y2(e):.1f}" for L, e, _ in sweep)
    parts.append(f'<polyline points="{pts}" fill="none" stroke="#2563eb" stroke-width="2.5"/>')
    for L, e, _ in sweep:
        parts.append(f'<circle cx="{x2(L):.1f}" cy="{y2(e):.1f}" r="3.5" fill="#ffffff" '
                     f'stroke="#2563eb" stroke-width="2"/>')
    for L, e, _ in sweep:
        if L in (0.05, 3.0, 10.0):
            parts.append(f'<text x="{x2(L):.1f}" y="{y2(e)-10:.1f}" font-size="12" fill="#2563eb" '
                         f'text-anchor="middle">{e:+.1f}%</text>')

    parts.append("</svg>")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(parts))


if __name__ == "__main__":
    main()
