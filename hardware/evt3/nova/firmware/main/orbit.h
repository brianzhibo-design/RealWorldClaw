#pragma once
#include <stdint.h>
#include <stdbool.h>
#define SIDE 240
#ifndef ORBIT_SCALE
#define ORBIT_SCALE 1
#endif
#define ORBIT_N (SIDE*ORBIT_SCALE)
#define ORBIT_BYTES (ORBIT_N*ORBIT_N*4u)
// Caller owns a 32-bit aligned working buffer with ORBIT_BYTES bytes.
// One instance per display worker. Storage is allocated once, before Wi-Fi.
void orbit_frame(uint8_t *surface,uint32_t ms,int state,int level,bool link,bool test);
void orbit_scan(uint16_t *pixels,int y,int rows,int orientation);
#if !defined(ESP_PLATFORM)
void orbit_rgb(uint8_t *out);
void orbit_reset(void);
#endif

#include "../../../device/firmware-common/portrait.h"
void orbit_portrait(uint8_t *surface,uint32_t ms,int state,int level,bool link,const portrait_t *art);
