//
// Created by xwj on 26/11/28.
//

#include "currentPID.h"
#include "config.h"

// 反馈电流低通截止频率（Hz）：滤 10 kHz 开关纹波与采样噪声，
// 对 1 Hz 控制带宽绰绰有余；电流环要求更快时再调大
#define CURRENT_PID_I_CUTOFF  200.0f

void CurrentPID_init(CurrentPID_t *c, PWM_t *pwm, CurrentSense_t *cs,
                     const float *i_fb, float P, float I, float D, float limit) {
  c->pwm = pwm;
  c->cs = cs;
  c->i_fb = i_fb;
  c->sign = 1;
  lpf_init(&c->lpf, CURRENT_PID_I_CUTOFF, CONFIG_PWM_FREQUENCY);
  PIDController_init(&c->pid, P, I, D, 0.f, limit);
}

void CurrentPID_setSign(CurrentPID_t *c, int sign) {
  c->sign = (sign >= 0) ? 1 : -1;
}

float monitor_i;
float CurrentPID_setCurrent(CurrentPID_t *c, float ref_I) {
  if (!c->cs->isReady) {
    return c->pid.output;
  }
  c->cs->isReady = 0;
  float i_f = lpf_process(&c->lpf, *c->i_fb); // 先滤纹波再进 PID
  monitor_i = i_f;
  float u = PIDController_update(&c->pid, ref_I - i_f);
  u *= c->sign;
  PWM_SetBridgeVoltage(c->pwm, u);
  return u;
}
