
// Created by xwj on 1/13/26.
//

#include "DRV830X.h"
#include "FOCDriver.h"
#include "Motor.h"
#include "QAM.h"
#include "adc.h"
#include "adc_sampling.h"
#include "config.h"
#include "configODrive.h"
#include "currentSense.h"
#include "debug.h"
#include "foc.h"
#include "mt6835.h"
#include "pwm.h"
#include "sensor.h"
#include "tim.h"
#include <stdio.h>

extern Motor_t motor;
float g_t;
extern Sensor_t sensor;
extern CurrentSense_t CurrentSense;

DebugParam_t DebugParam;

void Motor_UpdatePID(Motor_t* motor) {
  DebugParam.delta_value = 20;
  float delta_value = DebugParam.delta_value;
  if (GetInterval_ms(2100)) {
    motor->PID_iVelDegree.P +=  delta_value;
  }
  if (motor->PID_iVelDegree.P >= delta_value*3) {
    motor->PID_iVelDegree.P = 00.f;
  }

}

void Motor_runMode_stepDegreesTime(Motor_t *motor) {
  DebugParam.delta_value = 20.f; //A
  // static int last_t = 0, now_t = 0;
  // now_t = HAL_GetTick();
  // if (now_t - last_t >= 1000) {
  //   motor->ref +=  DebugParam.delta_current;
  //   last_t = now_t;
  // }
  float delta_vel = 10.f;
  if (GetInterval_ms(1000)) {
    motor->ref +=  DebugParam.delta_value;
    motor->PID_iVelDegree.P += delta_vel;
  }
  if (motor->ref >= DebugParam.delta_value*8) {
    motor->ref = 1.f;
  }

  if (motor->PID_iVelDegree.P >= delta_vel * 4) {
    motor->PID_iVelDegree.P = 10;
  }

}
void debug_motorSetTime(void) {
  printf("\r\n");
  Motor_InitConfig(&motor);

  // PWM_Init(&motor.FOCDriver.pwm);
  // CurrentSense_Init(motor.pCurrentSense);
  // Sensor_Init(&motor.Sensor);
  DebugParam.ref = 1;
  motor.ref = DebugParam.ref;

  delay_ms(1000);

  while (1) {

    // Motor_runMode_stepVelocity(&motor);
    // Motor_runMode_stepCurrent(&motor);
    Motor_runMode_stepDegreesTime(&motor);
    // Motor_UpdatePID(&motor);
    // Motor_runMode(&motor);
    Motor_move(&motor, motor.ref);

  }
}
void debug_motorConfig(void) {
  printf("\r\n");
  Motor_InitConfig(&motor);

  // PWM_Init(&motor.FOCDriver.pwm);
  // CurrentSense_Init(motor.pCurrentSense);
  // Sensor_Init(&motor.Sensor);
  DebugParam.ref = 1;
  motor.ref = DebugParam.ref;

  delay_ms(1000);
  coil_setPWM(&motor, 0.1f * 12, 0, 0);

  while (1) {

    //Motor_runMode(&motor);
    Motor_move(&motor, motor.ref);

  }
}
void debug_motorCurrent(void) {

  printf("\r\n");
  Motor_InitConfig(&motor);
  delay_ms(1000);

  while (1) {

    Motor_move(&motor, DebugParam.ref);

  }
}


void debug_sensor(void){
  Sensor_Example();

}
void debug_motor_with_current(void) {
  // CurrentSense_Example();
  Motor_linkCurrentSense(&motor, &CurrentSense);
  Motor_CurrentSenseInit(&motor);
  Motor_Driver_Init();
  motor.controllerType = ControllerType_velocityOpenLoop;

  motor.Sensor.sensorType = Sensor_MT6835;
  motor.isEnabled = 1;
  Motor_SensorInit(&motor);

  delay_ms(1000);
  while (1) {
    // Motor_velocityOpenLoop(&motor, 1);
    // motor.pCurrentSense->isReady = 0;
    Motor_move(&motor, 1);
    // printf("%f\n", motor.velocity);

    // delay_ms(1);
  }
}

void debug_motor(void) {
 Motor_Driver_Init();
  while (1) {
    Motor_velocityOpenLoop(&motor, 1);
    delay_ms(1);
  }

}
void debug_MotorMT6835(void) {
  // Motor_InitConfig(&motor);
  ConfigMotor_ODrive(&motor);



  Sensor_Init(&motor.Sensor);
  while (1) {

    motor.velocity = Motor_getVelocity(&motor);
    printf("angle:%f\n", motor.Sensor.angle);
    delay_ms(10);
  }

}
void debug_mt6835(void) {
  MT6835_Example_BasicUsage();

}
void debug_driver(void) {
  FOCDriver_PWM_Init();
  while (1) {

  }

}
void debug_pwm(void) {
   PWM_Example();
  //FOCDriver_PWM_Init();

  while (1) {

  }


}
void debug_adc(void) {
  // ADC_Example();
  CurrentSense_Example();


}

void debug_drv830x(void) {
   //drv8301_example0();
  drv8301_example1();

}

CurrentSense_t CurrentSense_ODrive_coil = {
  .gain = 40,
  .r_sample = 0.001f,
  .tim_channel = TIM_CHANNEL_4,
  .adc_type = ADCType_2ADC,
  .ia_phase = 1, // ia_phase is rank1's current
  .ib_phase = 1, // ib_phase is rank2's current
  .phase = CurrentSensePhase_BC,
  .adc.hadc = &hadc1,
  .htim = &htim1,
  .adc.resolution = 4096


};

void setCurrentSense(CurrentSense_t *pCurrentSense) {
  CurrentSense = *pCurrentSense;

}

void current_pid(PIDController_t *pid, PWM_t *pwm, float ref_I) {
  float U_coil;

  if (CurrentSense.isReady) {
    CurrentSense.isReady = 0;
    float I_coil = CurrentSense.i_a;
    U_coil = PIDController_update(pid,  ref_I - I_coil);
    if (U_coil < 0) {
      U_coil  = - U_coil;
    }
    PWM_SetVoltage(pwm, U_coil);


  }

}

PIDController_t pid_coil  =  {
  .P = 1.f,
  .I = 0.1f,
  .D = 0,
  .output_ramp = 1,
  .limit = 1, //v
  .update_t = (float)(1/CONFIG_PWM_FREQUENCY)
};
float I_ref = -0.5f;
void debug_coil_pid(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);


  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);
  PID_init(&pid_coil);
  //PWM_SetVoltage(&pwm, 1.f);
  //PWM_SetVoltage(&pwm, 0.5f);
  //HAL_Delay(5000);
  //PWM_SetVoltage(&pwm, 1.0f);
  int flag_v = 0;
  int counter = 0;
  int flag_switch = 0;
  uint32_t now_time = HAL_GetTick();
  while (1) {
    counter++;
    uint32_t delta_t = HAL_GetTick() - now_time;
    if ( delta_t > 1e3) {
      now_time = HAL_GetTick();
      if (flag_switch) {
        flag_switch = 0;
      }
      else {
        flag_switch = 1;
      }
    }
    if (flag_switch) {
      I_ref = -1.f;
    }
    else {
      I_ref = -0.5f;
    }
    current_pid(&pid_coil, &pwm, I_ref);

  }


}
/**
 * @brief 在固定周期内循环切换 QAM 幅度
 *
 * 非阻塞实现，需要在循环中反复调用：每隔 period_ms 毫秒切换到
 * 幅度序列中的下一个值，到达末尾后回到开头，循环往复。
 *
 * @param pwm       PWM 句柄
 * @param levels    幅度序列（按顺序循环输出）
 * @param count     幅度序列长度
 * @param period_ms 每个幅度保持的时间（毫秒）
 */
static void QAM_AmplitudeCycle(PWM_t *pwm, const float *levels, int count, uint32_t period_ms) {
  static int index = 0;
  static uint32_t last_tick = 0;
  uint32_t now = HAL_GetTick();

  if (now - last_tick >= period_ms) {
    last_tick = now;
    PWM_SetVoltage(pwm, levels[index]);
    index++;
    if (index >= count) {
      index = 0;
    }
  }
}

void debug_coil(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  // QAM 幅度序列：低 -> 高，每个幅度保持 4000ms
  const float qam_levels[] = {0.0f, 1.f, 2.f};

  while (1) {
    QAM_AmplitudeCycle(&pwm, qam_levels,
                       (int)(sizeof(qam_levels) / sizeof(qam_levels[0])), 4000);
  }
}

/**
 * @brief 周期内时间点 -> QAM 幅度
 *
 * t_ratio：在一个周期内的相对位置，范围 0.0 ~ 1.0。
 * 例如 0.2 表示"每周期开始后 20% 的时刻"。
 */
typedef struct {
  float t_ratio;
  float amplitude;
} QAM_Step_t;

/**
 * @brief QAM_AmplitudeProfile 的运行状态
 *
 * 由调用者持有，清零即复位；不同实例之间互不影响。
 */
typedef struct {
  uint32_t last_tick;
  uint32_t phase_ms;
  int index;
  int initialized;
} QAM_ProfileState_t;

/**
 * @brief 在固定周期内的不同时间点切换 QAM 幅度
 *
 * 非阻塞实现，需要在循环中反复调用。每个周期 period_ms 毫秒，
 * 周期内按 steps 定义的时间点切换幅度，周期结束后自动从头重复。
 *
 * 例：period_ms = 10000，steps = {{0.0, 0.0}, {0.2, 1.0}, {0.6, 0.5}}
 *     则 0~2s 输出 0.0，2~6s 输出 1.0，6~10s 输出 0.5，如此循环。
 *
 * @param pwm        PWM 句柄
 * @param steps      时间点/幅度表（不要求排序；建议包含 t_ratio = 0 的项）
 * @param count      表长度
 * @param period_ms  周期长度（毫秒）
 * @param state      运行状态，首次使用前清零即可
 */
static void QAM_AmplitudeProfile(PWM_t *pwm, const QAM_Step_t *steps, int count,
                                 uint32_t period_ms, QAM_ProfileState_t *state) {
  if (period_ms == 0 || count <= 0) {
    return;
  }

  uint32_t now = HAL_GetTick();

  if (!state->initialized) {
    state->initialized = 1;
    state->last_tick = now;
    state->phase_ms = 0;
    state->index = -1;
  }

  // 推进周期内相位，跨周期自动回绕到 0
  state->phase_ms = (state->phase_ms + (now - state->last_tick)) % period_ms;
  state->last_tick = now;

  // 找出当前生效的时间点：t_ratio * period <= phase 中最大的那个
  int index = 0;
  uint32_t best_t = 0;
  for (int i = 0; i < count; i++) {
    uint32_t t = (uint32_t)(steps[i].t_ratio * (float)period_ms);
    if (t <= state->phase_ms && t >= best_t) {
      best_t = t;
      index = i;
    }
  }

  // 只在跨过时间点时才写 PWM，避免每毫秒重复设置
  if (index != state->index) {
    state->index = index;
    PWM_SetVoltage(pwm, steps[index].amplitude);
  }
}

/**
 * @brief 每周期起点强制输出 0，到达目标时间点后切换到目标幅度
 *
 * 与 QAM_AmplitudeProfile 的区别：
 *   - 每个周期开始时无条件输出 0（不依赖表里是否有 t_ratio = 0 的项）；
 *   - steps 中 t_ratio 必须 > 0，t_ratio = 0 的项会被忽略（起点固定为 0）。
 *
 * 例：period_ms = 10000，steps = {{0.2, 1.0}}
 *     则 0~2s 输出 0，2~10s 输出 1.0，下个周期开始时重新回到 0。
 *
 * @param pwm        PWM 句柄
 * @param steps      目标时间点/幅度表（t_ratio 需 > 0，可不排序）
 * @param count      表长度
 * @param period_ms  周期长度（毫秒）
 * @param state      运行状态，首次使用前清零即可
 */
static void QAM_AmplitudeGatedProfile(PWM_t *pwm, const QAM_Step_t *steps, int count,
                                      uint32_t period_ms, QAM_ProfileState_t *state) {
  if (period_ms == 0 || count <= 0) {
    return;
  }

  uint32_t now = HAL_GetTick();

  if (!state->initialized) {
    state->initialized = 1;
    state->last_tick = now;
    state->phase_ms = 0;
    state->index = -2;   // 哨兵：保证首次调用一定写一次 PWM
  }

  // 推进周期内相位，跨周期自动回绕到 0
  state->phase_ms = (state->phase_ms + (now - state->last_tick)) % period_ms;
  state->last_tick = now;

  // 周期起点默认 0（index = -1）；找出已到达的最晚时间点
  int index = -1;
  uint32_t best_t = 0;
  for (int i = 0; i < count; i++) {
    uint32_t t = (uint32_t)(steps[i].t_ratio * (float)period_ms);
    if (t > 0 && t <= state->phase_ms && t >= best_t) {
      best_t = t;
      index = i;
    }
  }

  // 跨过时间点或新周期开始时才写 PWM
  if (index != state->index) {
    state->index = index;
    PWM_SetVoltage(pwm, index < 0 ? 0.0f : steps[index].amplitude);
  }
}

/**
 * @brief 演示：周期 10s，每周期前 20% 输出 0，之后输出 1.0
 */
void debug_coil_gated(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  static const QAM_Step_t qam_steps[] = {
      {0.2f, 1.0f},   // 20% 处：0 -> 1.0
      //{0.4f, 0.5f},   // 20% 处：0 -> 1.0
  };
  QAM_ProfileState_t state = {0};

  while (1) {
    QAM_AmplitudeGatedProfile(&pwm, qam_steps,
                              (int)(sizeof(qam_steps) / sizeof(qam_steps[0])),
                              1000, &state);
  }
}
/**
 * @brief 一个"周期"的描述：该周期的长度 + 周期内的目标时间点表
 *
 * 每个周期开始时都会强制输出 0，然后按 steps 依次切换幅度。
 */
typedef struct {
  const QAM_Step_t *steps;   // 该周期的目标时间点表（t_ratio 0~1，0 = 周期起点立即生效）
  int count;                 // 表长度
  uint32_t period_ms;        // 该周期长度（毫秒）
} QAM_PeriodPattern_t;

/**
 * @brief QAM_AmplitudeSequence 的运行状态
 */
typedef struct {
  uint32_t last_tick;
  uint32_t phase_ms;         // 当前周期内已走过的时间
  int pattern_index;         // 当前处于第几个周期
  int step_index;            // 当前生效的目标点，-1 表示"周期起点，输出 0"
  int initialized;
} QAM_SequenceState_t;

/**
 * @brief 多个周期依次循环，每个周期起点幅度为 0，周期内按各自的时间点表切换
 *
 * 非阻塞实现，需要在循环中反复调用。patterns 中每一项代表一个周期，
 * 按数组顺序执行，走完最后一项后回到第一项，如此循环。
 *
 * 例：
 *   pattern_a: 周期 1000ms，{0.2 -> 1.0, 0.6 -> 0.5}
 *   pattern_b: 周期 500ms， {0.1 -> 0.5}
 *   则每 1500ms 为一个完整循环：
 *     0~200ms 0V，200~600ms 1.0V，600~1000ms 0.5V，
 *     然后进入 pattern_b：0~50ms 0V，50~500ms 0.5V，
 *     再回到 pattern_a，依此循环。
 *
 * @param pwm             PWM 句柄
 * @param patterns        周期表
 * @param pattern_count   周期个数
 * @param state           运行状态，首次使用前清零即可
 */
static void QAM_AmplitudeSequence(PWM_t *pwm, const QAM_PeriodPattern_t *patterns,
                                  int pattern_count, QAM_SequenceState_t *state) {
  if (patterns == NULL || pattern_count <= 0) {
    return;
  }

  uint32_t now = HAL_GetTick();

  if (!state->initialized) {
    state->initialized = 1;
    state->last_tick = now;
    state->phase_ms = 0;
    state->pattern_index = 0;
    state->step_index = -2;   // 哨兵：保证首次调用写一次 PWM
    PWM_SetVoltage(pwm, 0.0f); // 周期起点强制 0
  }

  state->phase_ms += now - state->last_tick;
  state->last_tick = now;

  // 跨周期：逐个推进 pattern；每进入一个新周期，先输出 0
  uint32_t duration = patterns[state->pattern_index].period_ms;
  while (duration > 0 && state->phase_ms >= duration) {
    state->phase_ms -= duration;
    state->pattern_index++;
    if (state->pattern_index >= pattern_count) {
      state->pattern_index = 0;
    }
    state->step_index = -1;
    PWM_SetVoltage(pwm, 0.0f);   // 新周期起点：幅度归 0
    duration = patterns[state->pattern_index].period_ms;
  }

  // 防御：周期长度非法（0）时保持 0 输出，避免死循环
  if (duration == 0) {
    PWM_SetVoltage(pwm, 0.0f);
    return;
  }

  // 在当前周期内找出已到达的最晚目标时间点
  const QAM_PeriodPattern_t *pattern = &patterns[state->pattern_index];
  int index = -1;
  uint32_t best_t = 0;
  for (int i = 0; i < pattern->count; i++) {
    uint32_t t = (uint32_t)(pattern->steps[i].t_ratio * (float)duration);
    if (t <= state->phase_ms && t >= best_t) {
      best_t = t;
      index = i;
    }
  }

  if (index != state->step_index) {
    state->step_index = index;
    PWM_SetVoltage(pwm, index < 0 ? 0.0f : pattern->steps[index].amplitude);
  }
}

/**
 * @brief QAM_AmplitudeSequenceHold 的运行状态
 */
typedef struct {
  uint32_t last_tick;
  uint32_t phase_ms;         // 当前周期内已走过的时间
  int pattern_index;         // 当前处于第几个 pattern
  int sub_period;            // pattern 内第几个周期：0 = 第一个，>=1 = 保持阶段
  int step_index;            // 当前生效的目标点，-1 表示"周期起点，输出 0"
  int initialized;
} QAM_HoldSequenceState_t;

/**
 * @brief 在 QAM_AmplitudeSequence 基础上，每个 pattern 结束后再保持 hold_periods 个周期
 *
 * 原来的行为：每个周期起点写 0，到目标时间点切换到目标幅度，周期结束又写 0。
 * 新行为：第一个周期仍然"起点 0 -> 目标时间点切幅度"；该周期结束后
 *         继续保持目标幅度 hold_periods 个完整周期，不写 0；
 *         保持结束后才回到 0，并进入下一个 pattern。
 *
 * 例：pattern 周期 1000ms，{0.2 -> 1.0}，hold_periods = 1
 *     0~200ms    0V      （第一个周期，起点 0）
 *     200~1000ms 1.0V    （到目标时间点切换）
 *     1000~2000ms 1.0V   （保持一个完整周期）
 *     2000ms     0V，进入下一个 pattern
 *
 * @param pwm             PWM 句柄
 * @param patterns        周期表
 * @param pattern_count   周期个数
 * @param hold_periods    每个 pattern 结束后额外保持的周期数（1 = 多保持一个周期）
 * @param state           运行状态，首次使用前清零即可
 */
static void QAM_AmplitudeSequenceHold(PWM_t *pwm, const QAM_PeriodPattern_t *patterns,
                                      int pattern_count, int hold_periods,
                                      QAM_HoldSequenceState_t *state) {
  if (patterns == NULL || pattern_count <= 0) {
    return;
  }
  if (hold_periods < 0) {
    hold_periods = 0;
  }

  uint32_t now = HAL_GetTick();

  if (!state->initialized) {
    state->initialized = 1;
    state->last_tick = now;
    state->phase_ms = 0;
    state->pattern_index = 0;
    state->sub_period = 0;
    state->step_index = -2;   // 哨兵：保证首次调用写一次 PWM
    PWM_SetVoltage(pwm, 0.0f); // pattern 起点强制 0
  }

  state->phase_ms += now - state->last_tick;
  state->last_tick = now;

  // 跨周期处理
  uint32_t duration = patterns[state->pattern_index].period_ms;
  while (duration > 0 && state->phase_ms >= duration) {
    state->phase_ms -= duration;

    if (state->sub_period < hold_periods) {
      // 进入保持阶段：幅度保持不变，不写 0
      state->sub_period++;
    }
    else {
      // 保持结束，进入下一个 pattern：起点归 0
      state->sub_period = 0;
      state->pattern_index++;
      if (state->pattern_index >= pattern_count) {
        state->pattern_index = 0;
      }
      state->step_index = -1;
      PWM_SetVoltage(pwm, 0.0f);
    }
    duration = patterns[state->pattern_index].period_ms;
  }

  // 防御：周期长度非法（0）时保持 0 输出，避免死循环
  if (duration == 0) {
    PWM_SetVoltage(pwm, 0.0f);
    return;
  }

  // 保持阶段：幅度维持上一个周期的值，不再按时间点表切换
  if (state->sub_period > 0) {
    return;
  }

  // 第一个周期：在当前周期内找出已到达的最晚目标时间点
  const QAM_PeriodPattern_t *pattern = &patterns[state->pattern_index];
  int index = -1;
  uint32_t best_t = 0;
  for (int i = 0; i < pattern->count; i++) {
    uint32_t t = (uint32_t)(pattern->steps[i].t_ratio * (float)duration);
    if (t <= state->phase_ms && t >= best_t) {
      best_t = t;
      index = i;
    }
  }

  if (index != state->step_index) {
    state->step_index = index;
    PWM_SetVoltage(pwm, index < 0 ? 0.0f : pattern->steps[index].amplitude);
  }
}

/**
 * @brief 演示：两个 pattern 交替，每个 pattern 结束后多保持一个周期
 *
 * pattern_a：第一个周期 20% 处切到 1.0V，之后再保持一个完整周期
 * pattern_b：第一个周期 60% 处切到 0.5V，之后再保持一个完整周期
 */
void debug_coil_sequence_hold(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  static const QAM_Step_t pattern_a[] = {
      {0.2f, 1.0f},   // 20% 处：0 -> 1.0
  };
  static const QAM_Step_t pattern_b[] = {
      {0.6f, 0.5f},   // 60% 处：0 -> 0.5
  };
  static const QAM_PeriodPattern_t patterns[] = {
      {pattern_a, (int)(sizeof(pattern_a) / sizeof(pattern_a[0])), 1000},
      {pattern_b, (int)(sizeof(pattern_b) / sizeof(pattern_b[0])), 1000},
  };
  QAM_HoldSequenceState_t state = {0};

  while (1) {
    // hold_periods = 1：每个 pattern 结束后多保持一个完整周期
    QAM_AmplitudeSequenceHold(&pwm, patterns,
                              (int)(sizeof(patterns) / sizeof(patterns[0])),
                              1, &state);
  }
}
/**
 * @brief 演示：两个不同周期交替
 *
 * pattern_a：周期 1000ms，20% 处 1.0V，60% 处 0.5V
 * pattern_b：周期 500ms， 10% 处 0.5V
 */
void debug_coil_sequence(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  static const QAM_Step_t pattern_a[] = {
      {0.2f, 1.0f},   // 20% 处：0 -> 1.0
      //{0.6f, 0.5f},   // 60% 处：1.0 -> 0.5
  };
  static const QAM_Step_t pattern_b[] = {
      {0.6f, 0.5f},   // 10% 处：0 -> 0.5
  };
  static const QAM_PeriodPattern_t patterns[] = {
      {pattern_a, (int)(sizeof(pattern_a) / sizeof(pattern_a[0])), 1000},
      {pattern_b, (int)(sizeof(pattern_b) / sizeof(pattern_b[0])), 1000},
  };
  QAM_SequenceState_t state = {0};

  while (1) {
    QAM_AmplitudeSequence(&pwm, patterns,
                          (int)(sizeof(patterns) / sizeof(patterns[0])), &state);
  }
}
// ---------------------------------------------------------------------------
// 16QAM：每个符号 = 一个相位（弧度）+ 一个幅度
//   相位：12 个，一个完整相位周期 2π 对应一个时间周期
//   幅度：3 档 {0.5, 1.0, 1.5} V
//   符号：16 个，表见 qam16_constellation，可按需修改
// ---------------------------------------------------------------------------
#define QAM16_PHASE_COUNT   12
#define QAM16_AMPLITUDE_CNT 3
#define QAM16_SYMBOL_COUNT  16
//#define QAM16_FREQUENCY     1  //1Hz (1000ms), 2Hz(500ms)
#define QAM16_PERIOD_MS     1000
#define QAM16_TWO_PI        6.28318530718f   // 2π

/**
 * @brief 16QAM 符号：相位（弧度）+ 幅度（V）
 */
typedef struct {
  float phase_rad;   // 0 ~ 2π，相位 2π 对应一个完整时间周期
  float amplitude;   // 目标 QAM 幅度（V）
} QAM16_Symbol_t;

/**
 * @brief 相位序号 -> 弧度，k 个相位点均分 2π
 */
#define QAM16_PHASE(k)  ((float)(k) * QAM16_TWO_PI / (float)QAM16_PHASE_COUNT)

/**
 * @brief 16 个符号的星座表，每项 = {相位(弧度), 幅度(V)}
 *
 * 默认排布：12 个相位轮流、3 个幅度轮流。直接改这个表即可换星座。
 */
static const QAM16_Symbol_t qam16_constellation[QAM16_SYMBOL_COUNT] = {
    {QAM16_PHASE(0),  0.5f}, {QAM16_PHASE(1),  1.0f}, {QAM16_PHASE(2),  1.5f},
    {QAM16_PHASE(3),  0.5f}, {QAM16_PHASE(4),  1.0f}, {QAM16_PHASE(5),  1.5f},
    {QAM16_PHASE(6),  0.5f}, {QAM16_PHASE(7),  1.0f}, {QAM16_PHASE(8),  1.5f},
    {QAM16_PHASE(9),  0.5f}, {QAM16_PHASE(10), 1.0f}, {QAM16_PHASE(11), 1.5f},
    {QAM16_PHASE(1),  0.5f}, {QAM16_PHASE(4),  1.5f}, {QAM16_PHASE(7),  0.5f},
    {QAM16_PHASE(10), 1.5f},
};

/**
 * @brief 演示：16QAM 符号循环发射（每个符号结束后再保持一个完整周期）
 *
 * 与 debug_coil_16qam 相同的星座，但每个符号的周期结束后
 * 再保持 hold_periods = 1 个完整周期，之后才回到 0 并进入下一个符号。
 *
 * 单个符号的时序（QAM16_PERIOD_MS = 2000ms，相位 30°）：
 *   0~166.7ms     0V      周期起点
 *   166.7~2000ms  目标幅度 到达相位时间点切换
 *   2000~4000ms   目标幅度 保持一个完整周期
 *   4000ms        0V     进入下一个符号
 *
 * 16 个符号一帧 = 16 × 2 × 2000ms = 64s。
 */
void debug_coil_16qam_hold(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  // 由星座表生成每个符号的周期描述
  static QAM_Step_t qam16_steps[QAM16_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam16_patterns[QAM16_SYMBOL_COUNT];

  for (int i = 0; i < QAM16_SYMBOL_COUNT; i++) {
    // 相位(弧度) -> 周期内相对时间：2π 对应 1 个周期
    qam16_steps[i].t_ratio   = qam16_constellation[i].phase_rad / QAM16_TWO_PI;
    qam16_steps[i].amplitude = qam16_constellation[i].amplitude;

    qam16_patterns[i].steps     = &qam16_steps[i];
    qam16_patterns[i].count     = 1;
    qam16_patterns[i].period_ms = QAM16_PERIOD_MS;
  }

  QAM_HoldSequenceState_t state = {0};

  while (1) {
    // hold_periods = 1：每个符号结束后多保持一个完整周期
    QAM_AmplitudeSequenceHold(&pwm, qam16_patterns, QAM16_SYMBOL_COUNT,
                              1, &state);
  }
}/**
 * @brief 演示：16QAM 符号循环发射
 *
 * 每个符号占一个周期（QAM16_PERIOD_MS）：
 *   周期起点强制 0V → 到达该符号相位对应的时间点后切到目标幅度 → 周期结束。
 *
 * 相位到时间的映射：phase_rad / 2π × 周期长度
 *   例：周期 2000ms，相位 2π/12（30°）→ 166.7ms 处切换到目标幅度。
 *   相位 0 → 周期起点立即切换（该符号没有 0V 段）。
 */
void debug_coil_16qam(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  // 由星座表生成每个符号的周期描述
  static QAM_Step_t qam16_steps[QAM16_SYMBOL_COUNT];
  static QAM_PeriodPattern_t qam16_patterns[QAM16_SYMBOL_COUNT];

  for (int i = 0; i < QAM16_SYMBOL_COUNT; i++) {
    // 相位(弧度) -> 周期内相对时间：2π 对应 1 个周期
    qam16_steps[i].t_ratio   = qam16_constellation[i].phase_rad / QAM16_TWO_PI;
    qam16_steps[i].amplitude = qam16_constellation[i].amplitude;

    qam16_patterns[i].steps     = &qam16_steps[i];
    qam16_patterns[i].count     = 1;
    qam16_patterns[i].period_ms = QAM16_PERIOD_MS;
  }

  QAM_SequenceState_t state = {0};

  while (1) {
    QAM_AmplitudeSequence(&pwm, qam16_patterns, QAM16_SYMBOL_COUNT, &state);
  }
}

/**
 * @brief 演示：周期 10s，每周期内 0% / 20% / 60% 三个时间点切换幅度
 */
void debug_coil_profile(void) {
  PWM_t pwm;

  drv8301_example1();
  PWM_Single_Example(&pwm);

  setCurrentSense(&CurrentSense_ODrive_coil);
  CurrentSense_Init(&CurrentSense);

  static const QAM_Step_t qam_steps[] = {
      {0.0f, 0.0f},   // 周期起点：0.0
      {0.2f, 1.0f},   // 20% 处：1.0
      {0.6f, 0.5f},   // 60% 处：0.5，直到周期结束
  };
  QAM_ProfileState_t state = {0};   // 清零 = 从周期起点开始

  while (1) {
    QAM_AmplitudeProfile(&pwm, qam_steps,
                         (int)(sizeof(qam_steps) / sizeof(qam_steps[0])),
                         1000, &state);
  }
}


void debug_main(void) {
  // 0. test
  // CurrentSense_Example();
  // debug_drv830x();
  // debug_mt6835();
  // debug_MotorMT6835();
  // debug_adc();
  // debug_pwm();
  // debug_motor();
  // debug_motor_with_current();
  // debug_motorSetTime();
  // debug_motorCurrent();
  // debug_sensor();
  // 1.ok
  //debug_motorConfig();
  //2. QAM
  // QAM_main();
  //3. coil
  //debug_coil();
  //3.1 coil QAM 周期内多点切换
  //debug_coil_profile();
  //3.2 coil QAM 每周期起点置 0，到时间点再切换
  //debug_coil_gated();
  //3.3 coil QAM 多周期序列（每个周期起点都为 0，周期内可多个时间点）
  //debug_coil_sequence();
  //3.4 coil 16QAM（12 相位 + 3 幅度，16 个符号）
  //debug_coil_16qam();
  //3.5 coil QAM 多周期序列，每个 pattern 结束后多保持一个周期
  //debug_coil_sequence_hold();
  //3.6 coil 16QAM，每个符号结束后多保持一个周期
  debug_coil_16qam_hold();
  //4. coil PID
  //debug_coil_pid();

}
