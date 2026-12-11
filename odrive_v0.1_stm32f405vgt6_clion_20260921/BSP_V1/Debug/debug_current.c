//
// Created by xwj on 26/11/29.
// 电流扫描：闭环把线圈电流逐档设置到目标值，观察跟踪/标定用。
// 结构仿照 debug_coil_bias_sweep（电压扫描），区别是每档由
// CurrentPID_setCurrent 闭环维持，而不是开环写电压。
//

#include "SEGGER_RTT.h"
#include "DRV830X.h"
#include "currentPID.h"
#include "stm32_hal.h"

// 扫描范围（A）与节奏：按线圈电阻/限幅调整，±1 A 在 ±PWM_VOLTAGE_LIMIT 内可闭环
#define I_SWEEP_MIN       (-0.4f)
#define I_SWEEP_MAX       (0.3f)
#define I_SWEEP_STEP      (0.02f)
#define I_SWEEP_SETTLE_MS 1000   // 先闭环到 0 并稳定
#define I_SWEEP_DWELL_MS  5000   // 每档维持时间

static CurrentPID_t cpid;
extern float monitor_i; // currentPID.c 里的滤波后反馈电流（调试导出）

// 定义在 currentSense.c / debug_main.c
extern CurrentSense_t CurrentSense;
extern CurrentSense_t CurrentSense_ODrive_coil;
extern void setCurrentSense(CurrentSense_t *pCurrentSense);

void debug_current_sweep(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Bridge_BC_Init(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  // 反馈用 B 相采样（BC 接法）；极性反了在 init 后加 CurrentPID_setSign(&cpid, -1)
  CurrentPID_init(&cpid, &pwm, &CurrentSense, &CurrentSense.i_b,
                  4.f, 40.f, 0.0f, PWM_VOLTAGE_LIMIT);

  int n_step = (int)((I_SWEEP_MAX - I_SWEEP_MIN) / I_SWEEP_STEP + 0.5f) + 1;
  if (n_step < 1) {
    n_step = 1;
  }

  // newlib-nano 不支持 printf 的 %f，统一用 mA/mV 整数打印
  int min_ma  = (int)(I_SWEEP_MIN * 1000.0f);
  int max_ma  = (int)(I_SWEEP_MAX * 1000.0f);
  int step_ma = (int)(I_SWEEP_STEP * 1000.0f);

  SEGGER_RTT_printf(0, "[I_SWEEP] %+d ~ %+d mA, step %d mA, %d steps, dwell %d ms\n",
         min_ma, max_ma, step_ma, n_step, I_SWEEP_DWELL_MS);

  // 先闭环到 0 并稳定，方便上位机开始采集
  uint32_t t_end = HAL_GetTick() + I_SWEEP_SETTLE_MS;
  while ((int32_t)(HAL_GetTick() - t_end) < 0) {
    CurrentPID_setCurrent(&cpid, 0.0f);
  }

  uint32_t cycle = 0;
  while (1) {
    SEGGER_RTT_printf(0, "[I_SWEEP] ==== cycle %u start (t=%u ms) ====\n",
           (unsigned)cycle, (unsigned)HAL_GetTick());

    for (int i = 0; i < n_step; i++) {
      float ref = I_SWEEP_MIN + I_SWEEP_STEP * (float)i;
      int ref_ma = (int)(ref * 1000.0f + (ref >= 0.0f ? 0.5f : -0.5f));
      SEGGER_RTT_printf(0, "[I_SWEEP] step %d/%d  ref=%+d mA  t=%u ms\n",
             i + 1, n_step, ref_ma, (unsigned)HAL_GetTick());

      // 本档维持时间内反复调闭环（每个电流采样跑一拍）
      t_end = HAL_GetTick() + I_SWEEP_DWELL_MS;
      uint32_t t_print = HAL_GetTick();
      while ((int32_t)(HAL_GetTick() - t_end) < 0) {
        float u = CurrentPID_setCurrent(&cpid, ref);
        if ((int32_t)(HAL_GetTick() - t_print) > 0) {
          t_print += 200;
          SEGGER_RTT_printf(0, "[I_SWEEP]   ref=%+d mA  i=%+d mA  u=%+d mV\n",
                 ref_ma, (int)(monitor_i * 1000.0f), (int)(u * 1000.0f));
        }
      }
    }

    cycle++;
  }
}


// =====================================================================
// 16-QAM 电流版：debug_coil_16qam_hold 的电流控制移植
// 幅度档不再是电压而是目标电流，由 CurrentPID_setCurrent 闭环跟踪；
// 时序状态机与 QAM_AmplitudeSequenceHold 一致（周期起点 0 -> 目标点切换 -> 保持）。
// 电流控制下 gap 就是 0 A，不需要 QAM16_BIAS_VOLTAGE 那样的电压偏置。
// =====================================================================

#define QAM16_I_BIAS     (-0.0f)

#define QAM16_I_PERIOD_MS    200
#define QAM16_I_SYMBOL_COUNT 16
#define QAM16_I_TWO_PI       6.28318530718f
#define QAM16_I_PI           3.14159265359f
#define QAM16_I_ATAN13       0.32175055440f   // atan(1/3) ≈ 18.43°
#define QAM16_I_ATAN3        1.24904577240f   // atan(3)   ≈ 71.57°
#define QAM16_I_BASE         1.f            // 内圈电流（A），整体缩放只改这里
#define QAM16_I_INNER        (QAM16_I_BASE * 1.0f + QAM16_I_BIAS)
#define QAM16_I_MID          (QAM16_I_BASE * 2.2360679f + QAM16_I_BIAS)
#define QAM16_I_OUTER        (QAM16_I_BASE * 3.0f + QAM16_I_BIAS)
// alt 表小偏置，与电压表 QAM16_AMP_180_BIAS(0.10)/AMP_BASE(0.5) 的比例一致
#define QAM16_I_180_BIAS     (-0.45f * QAM16_I_BASE)
#define QAM16_I_180_BIAS_OUT     (-0.6f * QAM16_I_BASE)

// 与 debug_main.c 中 QAM_Step_t / QAM_PeriodPattern_t 定义一致
typedef struct {
  float t_ratio;
  float amplitude;
} QAM_Step_t;

typedef struct {
  const QAM_Step_t *steps;
  int count;
  uint32_t period_ms;
} QAM_PeriodPattern_t;

typedef struct {
  float phase_rad;
  float amp;
} Qam16I_Symbol_t;

static const Qam16I_Symbol_t qam16_i_const[QAM16_I_SYMBOL_COUNT] = {
    // 对角方向：内圈 + 外圈
    {0.125f * QAM16_I_TWO_PI, QAM16_I_INNER}, {0.125f * QAM16_I_TWO_PI, QAM16_I_OUTER},  // 45°
    {0.375f * QAM16_I_TWO_PI, QAM16_I_INNER}, {0.375f * QAM16_I_TWO_PI, QAM16_I_OUTER},  // 135°
    {0.625f * QAM16_I_TWO_PI, QAM16_I_INNER}, {0.625f * QAM16_I_TWO_PI, QAM16_I_OUTER},  // 225°
    {0.875f * QAM16_I_TWO_PI, QAM16_I_INNER}, {0.875f * QAM16_I_TWO_PI, QAM16_I_OUTER},  // 315°
    // 中圈：8 个非对角角度
    {QAM16_I_ATAN13,             QAM16_I_MID},   //  18.43°
    {QAM16_I_ATAN3,              QAM16_I_MID},   //  71.57°
    {QAM16_I_PI - QAM16_I_ATAN3,  QAM16_I_MID},  // 108.43°
    {QAM16_I_PI - QAM16_I_ATAN13, QAM16_I_MID},  // 161.57°
    {QAM16_I_PI + QAM16_I_ATAN13, QAM16_I_MID},  // 198.43°
    {QAM16_I_PI + QAM16_I_ATAN3,  QAM16_I_MID},  // 251.57°
    {QAM16_I_TWO_PI - QAM16_I_ATAN3,  QAM16_I_MID},  // 288.43°
    {QAM16_I_TWO_PI - QAM16_I_ATAN13, QAM16_I_MID},  // 341.57°
};

// 与电压版 qam16_constellation_alt 同规则：>0.5 的相位 −0.5、幅度取负 + 小偏置
static const Qam16I_Symbol_t qam16_i_const_alt[QAM16_I_SYMBOL_COUNT] = {
    {0.125f * QAM16_I_TWO_PI,  QAM16_I_INNER},                        // 45°   不变
    {0.125f * QAM16_I_TWO_PI,  QAM16_I_OUTER},
    {0.375f * QAM16_I_TWO_PI,  QAM16_I_INNER},                        // 135°  不变
    {0.375f * QAM16_I_TWO_PI,  QAM16_I_OUTER},
    {0.125f * QAM16_I_TWO_PI, -QAM16_I_INNER + QAM16_I_180_BIAS},     // 225°
    {0.125f * QAM16_I_TWO_PI, -QAM16_I_OUTER + QAM16_I_180_BIAS_OUT},
    {0.375f * QAM16_I_TWO_PI, -QAM16_I_INNER + QAM16_I_180_BIAS},     // 315°
    {0.375f * QAM16_I_TWO_PI, -QAM16_I_OUTER + QAM16_I_180_BIAS_OUT},
    {QAM16_I_ATAN13,            QAM16_I_MID},                         //  18.43° 不变
    {QAM16_I_ATAN3,             QAM16_I_MID},                         //  71.57° 不变
    {QAM16_I_PI - QAM16_I_ATAN3,  QAM16_I_MID},                       // 108.43° 不变
    {QAM16_I_PI - QAM16_I_ATAN13, QAM16_I_MID},                       // 161.57° 不变
    {QAM16_I_ATAN13,           -QAM16_I_MID + QAM16_I_180_BIAS},      // 198.43°
    {QAM16_I_ATAN3,            -QAM16_I_MID + QAM16_I_180_BIAS},      // 251.57°
    {QAM16_I_PI - QAM16_I_ATAN3, -QAM16_I_MID + QAM16_I_180_BIAS},    // 288.43°
    {QAM16_I_PI - QAM16_I_ATAN13,-QAM16_I_MID + QAM16_I_180_BIAS},    // 341.57°
};

// 时序状态机：与 QAM_AmplitudeSequenceHold 完全一致，返回参考电流而不是写 PWM
typedef struct {
  uint32_t last_tick;
  uint32_t phase_ms;
  int pattern_index;
  int sub_period;
  int step_index;
  int initialized;
  float last_amp;   // 当前生效的参考电流
} Qam16I_HoldState_t;

static float Qam16I_HoldRef(const QAM_PeriodPattern_t *patterns, int pattern_count,
                            int hold_periods, Qam16I_HoldState_t *st) {
  if (patterns == NULL || pattern_count <= 0) {
    return 0.0f;
  }
  if (hold_periods < 0) {
    hold_periods = 0;
  }

  uint32_t now = HAL_GetTick();
  if (!st->initialized) {
    st->initialized = 1;
    st->last_tick = now;
    st->phase_ms = 0;
    st->pattern_index = 0;
    st->sub_period = 0;
    st->step_index = -2;
    st->last_amp = 0.0f;
    return 0.0f;                  // pattern 起点强制 0 A
  }

  st->phase_ms += now - st->last_tick;
  st->last_tick = now;

  uint32_t duration = patterns[st->pattern_index].period_ms;
  while (duration > 0 && st->phase_ms >= duration) {
    st->phase_ms -= duration;
    if (st->sub_period < hold_periods) {
      st->sub_period++;           // 保持阶段：电流维持
    } else {
      st->sub_period = 0;
      st->pattern_index++;
      if (st->pattern_index >= pattern_count) {
        st->pattern_index = 0;
      }
      st->step_index = -1;
      st->last_amp = 0.0f;        // 新 pattern 起点：电流归 0
    }
    duration = patterns[st->pattern_index].period_ms;
  }

  if (duration == 0) {
    return 0.0f;
  }
  if (st->sub_period > 0) {
    return st->last_amp;          // 保持阶段
  }

  // 第一个周期：找出已到达的最晚目标时间点
  const QAM_PeriodPattern_t *pattern = &patterns[st->pattern_index];
  int index = -1;
  uint32_t best_t = 0;
  for (int i = 0; i < pattern->count; i++) {
    uint32_t t = (uint32_t)(pattern->steps[i].t_ratio * (float)duration);
    if (t <= st->phase_ms && t >= best_t) {
      best_t = t;
      index = i;
    }
  }

  if (index != st->step_index) {
    st->step_index = index;
    st->last_amp = (index < 0 ? 0.0f : pattern->steps[index].amplitude);
  }
  return st->last_amp;
}

/**
 * @brief 16-QAM 电流版（hold 时序），参数含义与 debug_coil_16qam_hold 相同
 * @param use_alt 0 = 原星座，1 = 相位减 0.5、幅度取负（电流版直接输出负电流）
 */
void debug_coil_16qam_hold_current(int use_alt) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Bridge_BC_Init(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  CurrentPID_init(&cpid, &pwm, &CurrentSense, &CurrentSense.i_b,
                  4.f, 40.f, 0.0f, PWM_VOLTAGE_LIMIT);

  const Qam16I_Symbol_t *constellation =
      use_alt ? qam16_i_const_alt : qam16_i_const;

  static QAM_Step_t qam16_i_steps[QAM16_I_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam16_i_patterns[QAM16_I_SYMBOL_COUNT];

  for (int i = 0; i < QAM16_I_SYMBOL_COUNT; i++) {
    qam16_i_steps[i].t_ratio   = constellation[i].phase_rad / QAM16_I_TWO_PI;
    qam16_i_steps[i].amplitude = constellation[i].amp;
    qam16_i_patterns[i].steps     = &qam16_i_steps[i];
    qam16_i_patterns[i].count     = 1;
    qam16_i_patterns[i].period_ms = QAM16_I_PERIOD_MS;
  }

  Qam16I_HoldState_t st = {0};

  while (1) {
    // 时序引擎算出本拍的参考电流，10 kHz 闭环去跟踪
    float i_ref = Qam16I_HoldRef(qam16_i_patterns, QAM16_I_SYMBOL_COUNT, 1, &st);
    CurrentPID_setCurrent(&cpid, i_ref);
  }
}

/**
 * @brief 16QAM 电流版：原星座 + 新星座交错发送（一帧 32 符号）
 *
 * 与 debug_coil_16qam_both 相同的时序（每个位置先原表符号、再 alt 表符号，
 * hold_periods = 1），幅度档换成电流，由 CurrentPID_setCurrent 闭环跟踪。
 */
void debug_coil_16qam_both_current(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Bridge_BC_Init(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  CurrentPID_init(&cpid, &pwm, &CurrentSense, &CurrentSense.i_b,
                  4.f, 40.f, 0.0f, PWM_VOLTAGE_LIMIT);

  static QAM_Step_t qam16_i_steps[2 * QAM16_I_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam16_i_patterns[2 * QAM16_I_SYMBOL_COUNT];

  for (int i = 0; i < QAM16_I_SYMBOL_COUNT; i++) {
    // 每个位置依次放原星座、新星座的同一个符号
    const Qam16I_Symbol_t *pair[2] = {
        &qam16_i_const[i],
        &qam16_i_const_alt[i],
    };

    for (int j = 0; j < 2; j++) {
      int k = 2 * i + j;

      qam16_i_steps[k].t_ratio   = pair[j]->phase_rad / QAM16_I_TWO_PI;
      qam16_i_steps[k].amplitude = pair[j]->amp;

      qam16_i_patterns[k].steps     = &qam16_i_steps[k];
      qam16_i_patterns[k].count     = 1;
      qam16_i_patterns[k].period_ms = QAM16_I_PERIOD_MS;
    }
  }

  Qam16I_HoldState_t st = {0};

  while (1) {
    float i_ref = Qam16I_HoldRef(qam16_i_patterns,
                                 2 * QAM16_I_SYMBOL_COUNT, 1, &st);
    CurrentPID_setCurrent(&cpid, i_ref);
  }
}

/**
 * @brief 16QAM 电流版 + 偏置预热：正式星座图命令前，闭环维持 QAM 偏置电流
 *        旋转 5 s（只执行一次），然后进入正常的 16QAM hold 时序
 *
 * 用途：接收线圈在偏置场下先转 5 s，上位机采集"纯偏置"参考段
 *       （剩磁/偏置的 1 Hz 投影），RTT 打印星座图开始时刻便于对齐时间轴。
 *
 * @param use_alt 0 = 原星座，1 = 相位减 0.5、幅度取负（同 hold_current）
 */
#define QAM16_I_BIAS_ROTATE_MS  5000    // 偏置旋转时长（ms），只执行一次

void debug_coil_16qam_hold_current_bias(int use_alt) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Bridge_BC_Init(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  CurrentPID_init(&cpid, &pwm, &CurrentSense, &CurrentSense.i_b,
                  4.f, 40.f, 0.0f, PWM_VOLTAGE_LIMIT);

  // ---- 预热阶段（只执行一次）：闭环维持偏置电流，接收线圈旋转采集 ----
  SEGGER_RTT_printf(0, "[QAM_I] bias start %d mA, %u ms\n",
                    (int)(QAM16_I_BIAS * 1000.0f), (unsigned)QAM16_I_BIAS_ROTATE_MS);
  uint32_t t_end = HAL_GetTick() + QAM16_I_BIAS_ROTATE_MS;
  while ((int32_t)(HAL_GetTick() - t_end) < 0) {
    CurrentPID_setCurrent(&cpid, QAM16_I_BIAS);
  }
  SEGGER_RTT_printf(0, "[QAM_I] bias done (t=%u ms), constellation start\n",
                    (unsigned)HAL_GetTick());

  // ---- 正式星座图时序（与 debug_coil_16qam_hold_current 完全相同）----
  const Qam16I_Symbol_t *constellation =
      use_alt ? qam16_i_const_alt : qam16_i_const;

  static QAM_Step_t qam16_i_steps[QAM16_I_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam16_i_patterns[QAM16_I_SYMBOL_COUNT];

  for (int i = 0; i < QAM16_I_SYMBOL_COUNT; i++) {
    qam16_i_steps[i].t_ratio   = constellation[i].phase_rad / QAM16_I_TWO_PI;
    qam16_i_steps[i].amplitude = constellation[i].amp;
    qam16_i_patterns[i].steps     = &qam16_i_steps[i];
    qam16_i_patterns[i].count     = 1;
    qam16_i_patterns[i].period_ms = QAM16_I_PERIOD_MS;
  }

  Qam16I_HoldState_t st = {0};

  while (1) {
    float i_ref = Qam16I_HoldRef(qam16_i_patterns, QAM16_I_SYMBOL_COUNT, 1, &st);
    CurrentPID_setCurrent(&cpid, i_ref);
  }
}

// =====================================================================
// 64-QAM（标准方形星座，8×8 网格）极坐标表
// 坐标 i,j ∈ {±1,±3,±5,±7}：半径比 1:√5:3:√13:√17:5:√29:√37:7，
// 角度 = atan(j/i) 在四个象限展开。共 64 个符号：
//   4 条对角线方向（45/135/225/315）各 4 个半径 = 16
//   其余 12 个角度每象限各 1 个点 = 48
// =====================================================================

// 峰值电流与 16QAM 对齐：64QAM 最大半径是 7×内圈，16QAM 是 3×内圈
#define QAM64_I_BASE         (QAM16_I_BASE * 3.0f / 7.0f)
#define QAM64_I_PERIOD_MS    QAM16_I_PERIOD_MS
#define QAM64_I_SYMBOL_COUNT 64

// 9 档半径（相对内圈）
#define QAM64_I_R1     (QAM64_I_BASE * 1.0f)
#define QAM64_I_R5     (QAM64_I_BASE * 2.2360679f)   // √5
#define QAM64_I_R3     (QAM64_I_BASE * 3.0f)
#define QAM64_I_R13    (QAM64_I_BASE * 3.6055513f)   // √13
#define QAM64_I_R17    (QAM64_I_BASE * 4.1231056f)   // √17
#define QAM64_I_R5F    (QAM64_I_BASE * 5.0f)
#define QAM64_I_R29    (QAM64_I_BASE * 5.3851648f)   // √29
#define QAM64_I_R37    (QAM64_I_BASE * 6.0827625f)   // √37
#define QAM64_I_R7     (QAM64_I_BASE * 7.0f)

// 角度常数 atan(p/q)
#define QAM64_I_ATAN17 0.14189705460f   // atan(1/7) ≈  8.13°
#define QAM64_I_ATAN15 0.19739555985f   // atan(1/5) ≈ 11.31°
#define QAM64_I_ATAN13 0.32175055440f   // atan(1/3) ≈ 18.43°
#define QAM64_I_ATAN37 0.40488957554f   // atan(3/7) ≈ 23.20°
#define QAM64_I_ATAN35 0.54041950027f   // atan(3/5) ≈ 30.96°
#define QAM64_I_ATAN57 0.62024948598f   // atan(5/7) ≈ 35.54°
#define QAM64_I_ATAN75 0.95054684081f   // atan(7/5) ≈ 54.46°
#define QAM64_I_ATAN53 1.03037682652f   // atan(5/3) ≈ 59.04°
#define QAM64_I_ATAN73 1.16590454051f   // atan(7/3) ≈ 66.80°
#define QAM64_I_ATAN3  1.24904577240f   // atan(3)   ≈ 71.57°
#define QAM64_I_ATAN5  1.37340076695f   // atan(5)   ≈ 78.69°
#define QAM64_I_ATAN7  1.42886901662f   // atan(7)   ≈ 81.87°

static const Qam16I_Symbol_t qam64_i_const[QAM64_I_SYMBOL_COUNT] = {
    // 对角线方向：45° / 135° / 225° / 315°，各 4 个半径 (1,1),(3,3),(5,5),(7,7)
    {QAM16_I_PI / 4.0f, QAM64_I_R1},  //  45.00°  r=1R
    {QAM16_I_PI / 4.0f, QAM64_I_R3},  //  45.00°  r=3R
    {QAM16_I_PI / 4.0f, QAM64_I_R5F}, //  45.00°  r=5R
    {QAM16_I_PI / 4.0f, QAM64_I_R7},  //  45.00°  r=7R
    {QAM16_I_PI - (QAM16_I_PI / 4.0f), QAM64_I_R1},  // 135.00°  r=1R
    {QAM16_I_PI - (QAM16_I_PI / 4.0f), QAM64_I_R3},  // 135.00°  r=3R
    {QAM16_I_PI - (QAM16_I_PI / 4.0f), QAM64_I_R5F}, // 135.00°  r=5R
    {QAM16_I_PI - (QAM16_I_PI / 4.0f), QAM64_I_R7},  // 135.00°  r=7R
    {QAM16_I_PI + (QAM16_I_PI / 4.0f), QAM64_I_R1},  // 225.00°  r=1R
    {QAM16_I_PI + (QAM16_I_PI / 4.0f), QAM64_I_R3},  // 225.00°  r=3R
    {QAM16_I_PI + (QAM16_I_PI / 4.0f), QAM64_I_R5F}, // 225.00°  r=5R
    {QAM16_I_PI + (QAM16_I_PI / 4.0f), QAM64_I_R7},  // 225.00°  r=7R
    {QAM16_I_TWO_PI - (QAM16_I_PI / 4.0f), QAM64_I_R1},  // 315.00°  r=1R
    {QAM16_I_TWO_PI - (QAM16_I_PI / 4.0f), QAM64_I_R3},  // 315.00°  r=3R
    {QAM16_I_TWO_PI - (QAM16_I_PI / 4.0f), QAM64_I_R5F}, // 315.00°  r=5R
    {QAM16_I_TWO_PI - (QAM16_I_PI / 4.0f), QAM64_I_R7},  // 315.00°  r=7R

    // 象限 I：其余 12 个角度
    {QAM64_I_ATAN17, QAM64_I_R5F},  //   8.13°  r=5R
    {QAM64_I_ATAN15, QAM64_I_R13},  //  11.31°  r=√13
    {QAM64_I_ATAN13, QAM64_I_R5},   //  18.43°  r=√5
    {QAM64_I_ATAN37, QAM64_I_R29},  //  23.20°  r=√29
    {QAM64_I_ATAN35, QAM64_I_R17},  //  30.96°  r=√17
    {QAM64_I_ATAN57, QAM64_I_R37},  //  35.54°  r=√37
    {QAM64_I_ATAN75, QAM64_I_R37},  //  54.46°  r=√37
    {QAM64_I_ATAN53, QAM64_I_R17},  //  59.04°  r=√17
    {QAM64_I_ATAN73, QAM64_I_R29},  //  66.80°  r=√29
    {QAM64_I_ATAN3,  QAM64_I_R5},   //  71.57°  r=√5
    {QAM64_I_ATAN5,  QAM64_I_R13},  //  78.69°  r=√13
    {QAM64_I_ATAN7,  QAM64_I_R5F},  //  81.87°  r=5R

    // 象限 II
    {QAM16_I_PI - (QAM64_I_ATAN17), QAM64_I_R5F},  // 171.87°  r=5R
    {QAM16_I_PI - (QAM64_I_ATAN15), QAM64_I_R13},  // 168.69°  r=√13
    {QAM16_I_PI - (QAM64_I_ATAN13), QAM64_I_R5},   // 161.57°  r=√5
    {QAM16_I_PI - (QAM64_I_ATAN37), QAM64_I_R29},  // 156.80°  r=√29
    {QAM16_I_PI - (QAM64_I_ATAN35), QAM64_I_R17},  // 149.04°  r=√17
    {QAM16_I_PI - (QAM64_I_ATAN57), QAM64_I_R37},  // 144.46°  r=√37
    {QAM16_I_PI - (QAM64_I_ATAN75), QAM64_I_R37},  // 125.54°  r=√37
    {QAM16_I_PI - (QAM64_I_ATAN53), QAM64_I_R17},  // 120.96°  r=√17
    {QAM16_I_PI - (QAM64_I_ATAN73), QAM64_I_R29},  // 113.20°  r=√29
    {QAM16_I_PI - (QAM64_I_ATAN3),  QAM64_I_R5},   // 108.43°  r=√5
    {QAM16_I_PI - (QAM64_I_ATAN5),  QAM64_I_R13},  // 101.31°  r=√13
    {QAM16_I_PI - (QAM64_I_ATAN7),  QAM64_I_R5F},  //  98.13°  r=5R

    // 象限 III
    {QAM16_I_PI + (QAM64_I_ATAN17), QAM64_I_R5F},  // 188.13°  r=5R
    {QAM16_I_PI + (QAM64_I_ATAN15), QAM64_I_R13},  // 191.31°  r=√13
    {QAM16_I_PI + (QAM64_I_ATAN13), QAM64_I_R5},   // 198.43°  r=√5
    {QAM16_I_PI + (QAM64_I_ATAN37), QAM64_I_R29},  // 203.20°  r=√29
    {QAM16_I_PI + (QAM64_I_ATAN35), QAM64_I_R17},  // 210.96°  r=√17
    {QAM16_I_PI + (QAM64_I_ATAN57), QAM64_I_R37},  // 215.54°  r=√37
    {QAM16_I_PI + (QAM64_I_ATAN75), QAM64_I_R37},  // 234.46°  r=√37
    {QAM16_I_PI + (QAM64_I_ATAN53), QAM64_I_R17},  // 239.04°  r=√17
    {QAM16_I_PI + (QAM64_I_ATAN73), QAM64_I_R29},  // 246.80°  r=√29
    {QAM16_I_PI + (QAM64_I_ATAN3),  QAM64_I_R5},   // 251.57°  r=√5
    {QAM16_I_PI + (QAM64_I_ATAN5),  QAM64_I_R13},  // 258.69°  r=√13
    {QAM16_I_PI + (QAM64_I_ATAN7),  QAM64_I_R5F},  // 261.87°  r=5R

    // 象限 IV
    {QAM16_I_TWO_PI - (QAM64_I_ATAN17), QAM64_I_R5F},  // 351.87°  r=5R
    {QAM16_I_TWO_PI - (QAM64_I_ATAN15), QAM64_I_R13},  // 348.69°  r=√13
    {QAM16_I_TWO_PI - (QAM64_I_ATAN13), QAM64_I_R5},   // 341.57°  r=√5
    {QAM16_I_TWO_PI - (QAM64_I_ATAN37), QAM64_I_R29},  // 336.80°  r=√29
    {QAM16_I_TWO_PI - (QAM64_I_ATAN35), QAM64_I_R17},  // 329.04°  r=√17
    {QAM16_I_TWO_PI - (QAM64_I_ATAN57), QAM64_I_R37},  // 324.46°  r=√37
    {QAM16_I_TWO_PI - (QAM64_I_ATAN75), QAM64_I_R37},  // 305.54°  r=√37
    {QAM16_I_TWO_PI - (QAM64_I_ATAN53), QAM64_I_R17},  // 300.96°  r=√17
    {QAM16_I_TWO_PI - (QAM64_I_ATAN73), QAM64_I_R29},  // 293.20°  r=√29
    {QAM16_I_TWO_PI - (QAM64_I_ATAN3),  QAM64_I_R5},   // 288.43°  r=√5
    {QAM16_I_TWO_PI - (QAM64_I_ATAN5),  QAM64_I_R13},  // 281.31°  r=√13
    {QAM16_I_TWO_PI - (QAM64_I_ATAN7),  QAM64_I_R5F},  // 278.13°  r=5R
};

/**
 * @brief 64QAM 电流版（hold 时序），周期/保持逻辑与 16QAM 版相同
 */
void debug_coil_64qam_hold_current(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Bridge_BC_Init(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  CurrentPID_init(&cpid, &pwm, &CurrentSense, &CurrentSense.i_b,
                  4.f, 40.f, 0.0f, PWM_VOLTAGE_LIMIT);

  static QAM_Step_t qam64_i_steps[QAM64_I_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam64_i_patterns[QAM64_I_SYMBOL_COUNT];

  for (int i = 0; i < QAM64_I_SYMBOL_COUNT; i++) {
    qam64_i_steps[i].t_ratio   = qam64_i_const[i].phase_rad / QAM16_I_TWO_PI;
    qam64_i_steps[i].amplitude = qam64_i_const[i].amp;
    qam64_i_patterns[i].steps     = &qam64_i_steps[i];
    qam64_i_patterns[i].count     = 1;
    qam64_i_patterns[i].period_ms = QAM64_I_PERIOD_MS;
  }

  Qam16I_HoldState_t st = {0};

  while (1) {
    float i_ref = Qam16I_HoldRef(qam64_i_patterns, QAM64_I_SYMBOL_COUNT, 1, &st);
    CurrentPID_setCurrent(&cpid, i_ref);
  }
}

void debug_current(void) {
  //debug_current_sweep();
  debug_coil_16qam_hold_current(0);

}
