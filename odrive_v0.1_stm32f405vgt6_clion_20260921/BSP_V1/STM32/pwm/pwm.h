//
// Created by xwj on 1/14/26.
//

#ifndef ODRIVE_F407ZGT6_CMAKE_V0_2_20260104_PWM_H
#define ODRIVE_F407ZGT6_CMAKE_V0_2_20260104_PWM_H


#include "stm32_hal.h"

typedef enum {
  _6PWM,
  _3PWM
}PWM_Type;

// PWM_SetBridgeVoltage 的输出相位对：换接线时改这里选 AB 还是 BC
typedef enum {
  PWM_PAIR_AB,
  PWM_PAIR_BC
}PWM_Pair;

typedef struct PWM_t PWM_t;
struct PWM_t {
  TIM_HandleTypeDef* htim;
  int frequency;
  int resolution;
  int prescaler, autoreload; // prescaler, autoreload value
  PWM_Type pwm_type;
  PWM_Pair pair; // SetVoltageAB 输出相位对；由 PWM_Bridge_AB_Init / PWM_Bridge_BC_Init 设置

};

// 硬限幅：PWM_SetVoltage 输出电压上限（V）
// 用于防止调试时误设幅度导致满压损坏线圈。需要更大输出时改这里。
#define PWM_VOLTAGE_LIMIT   3.0f
// 母线电压（V），用于把电压换算成占空比
#define PWM_SOURCE_VOLTAGE  12.0f
int PWM_Init(PWM_t* pwm);
int PWM3_Init(PWM_t* pwm);
int PWM6_Init(PWM_t* pwm);
int PWM_Example(void);
int PWM_Single_Example(PWM_t* pwm);
int PWM_SetVoltage(PWM_t* pwm, float voltage);
// A/B 两相全桥：同时启动 CH1/CH1N + CH2/CH2N，支持带符号电压
int PWM_Bridge_AB_Init(PWM_t* pwm);
// B/C 两相全桥：启动 CH2/CH2N + CH3/CH3N，pair=BC；A 相保持 PWM_Single_Init 的已知态
int PWM_Bridge_BC_Init(PWM_t* pwm);
int PWM_SetBridgeVoltage(PWM_t* pwm, float voltage);

#endif // ODRIVE_F407ZGT6_CMAKE_V0_2_20260104_PWM_H
