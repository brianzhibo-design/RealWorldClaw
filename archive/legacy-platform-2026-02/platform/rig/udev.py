"""生成 udev 规则文本：把总线转接板和两路相机固定成 `/dev/rwc_arm`、`/dev/rwc_cam_wrist`、`/dev/rwc_cam_scene`。

设备名取自配置；转接板按 USB 的 VID/PID（到货后读，`udevadm info -a -n /dev/ttyACM0`），两路相机的型号相同，
所以按它们插的 USB 口（`KERNELS`）区分，插口路径到货后读。UVC 相机会注册两个 video 节点，规则用 `index==0` 选
取图的那个。**规则没有在真机上试过**，填入的值都是占位 `<...>`，没填完整时 `render_rules` 会报错。
"""

from __future__ import annotations

import re

from .config import RigConfig

_PLACEHOLDER = re.compile(r"<[^>]+>")


def render_rules(
    config: RigConfig,
    *,
    arm_vid_pid: tuple,
    camera_ports: dict,
    allow_placeholders: bool = False,
    arm_port: str = "",
    leader_port: str = "",
) -> str:
    """arm_vid_pid = (VID, PID)；camera_ports = {相机名: USB 口路径，如 "1-2"}。
    有主臂时（SO-101）两个总线转接板型号相同，只能按插的 USB 口区分：`arm_port` 与 `leader_port`。"""
    lines = [
        "# RWC 台架设备名（由 rig.udev 生成；放进 /etc/udev/rules.d/99-rwc.rules，改完执行 udevadm control --reload）"
    ]
    arm = str(config.bus.port).rsplit("/", 1)[-1]
    vid_pid = f'ATTRS{{idVendor}}=="{arm_vid_pid[0]}", ATTRS{{idProduct}}=="{arm_vid_pid[1]}"'
    if config.leader is None:
        lines.append(f'SUBSYSTEM=="tty", {vid_pid}, SYMLINK+="{arm}", MODE="0660", GROUP="dialout"')
    else:
        leader = str(config.leader.bus.port).rsplit("/", 1)[-1]
        for link, port, label in ((arm, arm_port, "从臂"), (leader, leader_port, "主臂")):
            port = port or f"<{label}转接板的 USB 口路径>"
            lines.append(
                f'SUBSYSTEM=="tty", {vid_pid}, KERNELS=="{port}", SYMLINK+="{link}", MODE="0660", GROUP="dialout"'
            )
    for cam in config.cameras:
        link = str(cam.device).rsplit("/", 1)[-1]
        port = camera_ports.get(cam.name, f"<{cam.name} 的 USB 口路径>")
        lines.append(
            f'SUBSYSTEM=="video4linux", ATTRS{{index}}=="0", KERNELS=="{port}", SYMLINK+="{link}", '
            f'MODE="0660", GROUP="video"'
        )
    text = "\n".join(lines) + "\n"
    if not allow_placeholders and _PLACEHOLDER.search(text):
        raise ValueError("还有没填的值：" + ", ".join(sorted(set(_PLACEHOLDER.findall(text)))))
    return text
