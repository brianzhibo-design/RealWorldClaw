# EVT2 · Node-1 Rev B, Nova and Prism

**Engineering review only · HOLD.** The three PCB designs and ESP-IDF firmware have been checked on a computer. Fabrication, bring-up, communication between physical boards, isolation, sensor accuracy and display optics remain unverified. Keep the fabrication files on hold pending engineering review and first-article tests.

[三板首件说明](delivery/首件说明.md) · [验收记录表](delivery/三板验收.csv) · [外购物料](delivery/三板外购物料.csv) · [显示模拟](delivery/Luma.md)

| Board | Design | Application |
| --- | --- | --- |
| [Node-1 Rev B](node1/README.md) | [KiCad project](node1/eda/Node1.kicad_pro) · 172 × 132 mm · six layers | [Field I/O](node1/firmware/FIELD.md), [uplinks](node1/firmware/UPLINK.md) and a local status feed |
| [Nova](nova/README.md) | [KiCad project](nova/eda/Nova.kicad_pro) · Ø86 mm · six layers | [Display](nova/docs/display.md), [local audio and IMU](nova/docs/audio.md), buttons and a separate optical assembly |
| [Prism](prism/README.md) | [KiCad project](prism/eda/Prism.kicad_pro) · 54 × 54 mm · four layers | Dedicated display with OLED or LCD, [fixture](prism/mechanical/README.md) and [simulated reflection](prism/output/Prism-glass-sim.mp4) |

[Node-1 Rev A](../node-1/README.md) retains its existing hardware, firmware, enclosure and host integration. Rev B uses an ESP32-S3 and a separate layout, pin map and firmware. Use the matching revision throughout. Compatibility with Rev A accessories or host software has not been established.

### What runs locally

Node-1 exposes seven display states. Nova and Prism can each display the state independently or operate locally without Node-1. They share [the renderer](nova/firmware/main/orbit.c) and [the link code](device/firmware-common/). Keep these directories together. The [serial utility](device/console.py) can drive state changes. The display applications contain no speech recognition, AI model or cloud account.

### Verify the checkout

Run the following from `hardware/evt2` in Bash with Python 3.12, KiCad CLI 10.0.9, a C11 compiler and ESP-IDF 5.5.2. Load the ESP-IDF environment first. The board generation scripts target the macOS KiCad bundle. Opening the checked-in KiCad projects and reviewing the tables does not require regenerating the boards.

```bash
set -e
export IDF_COMPONENT_MANAGER=0
for board in node1 nova prism; do
  (
    cd "$board"
    python3 -B tools/verify.py
    mkdir -p build
    kicad-cli sch erc --format json --severity-all --exit-code-violations -o build/erc.json eda/*.kicad_sch
    kicad-cli pcb drc --format json --schematic-parity --refill-zones --severity-all --exit-code-violations -o build/drc.json eda/*.kicad_pcb
    idf.py -C firmware build
  )
done
python3 -B delivery/tools/test_console.py
cc -std=c11 -Wall -Wextra -Werror delivery/tools/test_ip.c -o node1/build/test_ip
node1/build/test_ip
```

The table checks use the component and routing snapshots under each board's `output/review/` on a clean checkout. They use local routing inputs after a full regeneration in `build/`. For design changes, run the board-specific generation and export steps in a separate copy, verify the resulting tables and refresh the matching snapshots together. The recorded reports and drawing exports describe the reviewed revision. Run [the optional media checks](delivery/Luma.md) with Clang and FFmpeg. The glass simulation additionally needs Blender.

### First articles

[Pairing and flashing instructions](device/烧录.md) describe generating fresh per-kit images outside the repository. Keep all paired images and station records private. Existing EVT2 displays have a separate [application-only update procedure](delivery/应用升级.md). No provisioning, flash writes or network deployment are part of source verification.

### Library attribution

The [repository licensing table](../../LICENSING.md) applies to this directory. The following adapted library files retain the [KiCad library contributors' licence](https://www.kicad.org/libraries/license/), [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) with the KiCad library exception.

- [Node-1 project footprints](node1/eda/Node1.pretty/) adapt the KiCad USB_A_Molex_67643_Horizontal and Phoenix MKDS 1,5/3 board-edge silkscreens and the BUS_PCI_Express_Mini_Full mounting holes. [Preparation script](node1/tools/prepare_lib.py).
- [Nova amplifier footprint](nova/eda/Nova.pretty/ADI_T1633_4_LP90_0031.kicad_mod) adapts the KiCad TQFN-16-1EP 3 × 3 mm footprint to the MAX98357AETE+T land pattern.
