#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Call exactly once before attaching W5500 to SPI2_HOST. Missing peripherals
 * are reported in the snapshot and do not prevent other devices from working. */
esp_err_t field_init(void);
void field_poll(void);                         /* from the main loop, every 20 ms */
void field_json(char *out, size_t cap);         /* reserve 1536 bytes */
bool field_cmd(const char *line, char *out, size_t cap);  /* local UART only */

/* P00..P07 = bits 0..7, P10..P17 = bits 8..15. Public write mask 0x001B. */
esp_err_t field_io_read(uint16_t *value);
esp_err_t field_io_write(uint16_t mask, uint16_t bits);

#ifdef __cplusplus
}
#endif
