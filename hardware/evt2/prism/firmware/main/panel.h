#pragma once
#include "viewport.h"
bool panel_init(bool is_lcd);
bool panel_draw(const viewport_t *v,bool pattern,unsigned brightness);
