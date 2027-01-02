#pragma once
#include <stdbool.h>
#include <stddef.h>
#include "esp_err.h"

#ifdef __cplusplus
extern "C" {
#endif
/* field_init, esp_netif_init and the default event loop must already exist. */
esp_err_t uplink_init(void);
void uplink_poll(void);
void uplink_json(char *out, size_t cap);   /* reserve 1024 bytes */
bool uplink_cmd(const char *line, char *out, size_t cap); /* trusted local console */
#ifdef __cplusplus
}
#endif
