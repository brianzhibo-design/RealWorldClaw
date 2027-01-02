"""Compile the production C bodies against deterministic host peripherals.
Exact source anchors make refactors fail closed rather than silently testing a copy.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
from subprocess import run

here = Path(__file__).resolve().parent
root = here.parent
field = (root / 'node1/firmware/main/field.c').read_text()
up = (root / 'node1/firmware/main/uplink.c').read_text()
aud = (root / 'nova/firmware/main/periph.c').read_text()
kit = (root / 'device/firmware-common/kit.h').read_text()


def section(src, first, after):
    i = src.index(first)
    return src[i:src.index(after, i)]


def function(src, name):
    return section(src, name, '\n}') + '\n}\n'


with TemporaryDirectory() as td:
    d = Path(td)
    (d / 'logic.inc').write_text('\n'.join([
        section(field, 'static void low(', 'static esp_err_t get_reg('),
        section(field, 'static int bcd(', 'static esp_err_t rtc_read('),
        section(field, 'static uint16_t rtu_crc(', '/* MCP2518FD'),
        section(field, 'static bool number(', 'static esp_err_t serial_command('),
        function(field, 'static void remember('),
        section(field, 'static const uint8_t dlc_size', 'static void low('),
        function(field, 'static esp_err_t can_send('),
        function(up, 'static bool valid_apn('),
        function(aud, 'static int read_block('),
        section(kit, 'static const char *const faces', 'static inline uint32_t now_ms'),
        function(kit, 'static inline void serial_tick('),
    ]))
    (d / 'power.inc').write_text(section(up,'enum {\n    KEY','typedef struct {\n    bool usb, at'))
    (d / 'controller.inc').write_text(function(up,'static void control_task('))
    run(['cc','-std=c11','-Wall','-Wextra','-Werror','-Wno-unused-parameter',
         '-O1','-fsanitize=address,undefined','-fno-sanitize-recover=all',
         '-I',td,str(here/'scenario.c'),'-lm','-o',str(d/'host')],check=True)
    run([d/'host'],check=True)
