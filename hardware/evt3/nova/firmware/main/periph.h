#pragma once
#include <stddef.h>
#include <stdbool.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif
esp_err_t periph_init(void);
bool periph_cmd(const char *line, char *out, size_t cap);
void periph_json(char *out, size_t cap);  /* reserve 768 bytes */
bool periph_tap(void);
void periph_enable_tap(bool on);
int periph_level(void);                   /* 0..100, zero during mute or playback */
#ifdef __cplusplus
}
#endif
