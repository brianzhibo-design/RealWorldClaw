export const boards = [
  {
    id: "prism",
    name: "Prism",
    size: "54 × 54 mm",
    layers: 4,
    title: ["A face in glass", "玻璃里的 AI 形象"],
    detail: [
      "An OLED or LCD below a 25.4 mm optical cube creates a reflected image. Preview the three poses or draw your own.",
      "藏在玻璃下方的 OLED 或 LCD 通过 25.4 mm 玻璃块反射成像。试试光标的三个动作，或画一个自己的角色。",
    ],
  },
  {
    id: "nova",
    name: "Nova",
    size: "Ø 86 mm",
    layers: 6,
    title: ["A tap on the desk", "桌面轻敲交互"],
    detail: [
      "A round base for a display, motion sensing and local audio. Try a tap sequence with the optional knock detector enabled.",
      "圆形底板提供显示、运动感知和本地音频。模拟开启敲击识别，看看它如何回应轻敲，又如何忽略重复触发。",
    ],
  },
  {
    id: "node1",
    name: "Node-1",
    size: "172 × 132 mm",
    layers: 6,
    title: ["Field controller", "工业现场控制器"],
    detail: [
      "Follow a simulated sensor read and a local output pulse. A stalled worker cancels the pulse. This page never operates hardware.",
      "模拟读取传感器并触发本地输出脉冲。工作线程超时后，控制器会提前关断输出。网页不会操作真实硬件。",
    ],
  },
] as const;

export type Frame = readonly [number, string, string, string, 0 | 1 | 2];
export type Scene = { title: [string, string]; frames: Frame[] };
// Times are logical event times. The player slows down short transitions for readability.
export const scenes: Scene[] = [
  {
    title: ["Codex task", "Codex 任务"],
    frames: [
      [0, "auto", "Waiting for a task", "等待任务", 0],
      [500, "think", "Reading the task", "开始处理任务", 1],
      [2500, "speak", "Returning a response", "正在回复", 1],
      [4000, "ok", "Task completed", "任务完成", 2],
      [6000, "auto", "Control returned to the device", "交还设备控制", 0],
    ],
  },
  {
    title: ["Double tap", "敲击反馈"],
    frames: [
      [0, "knock on", "Opt-in detector enabled", "开启敲击识别", 0],
      [900, "idle", "Quiet interval complete", "已满足静止时间", 0],
      [910, "ok", "480 mg change detected", "检测到 480 mg 变化", 2],
      [920, "hold", "Repeated impact ignored", "忽略连续冲击", 2],
      [5930, "idle", "Feedback ended", "反馈结束", 0],
    ],
  },
  {
    title: ["I/O timeout", "输出保护"],
    frames: [
      [0, "RTU 03", "Read holding register 0", "读取保持寄存器 0", 1],
      [40, "OK 42", "CRC checked, sample value 42", "校验通过，示例读数 42", 2],
      [
        100,
        "DO1 · ON",
        "Local pulse requested for 2 s",
        "本地请求输出 2 秒",
        1,
      ],
      [
        600,
        "DO1 · OFF",
        "No heartbeat for 500 ms",
        "心跳中断 500 ms，关断输出",
        0,
      ],
      [900, "idle", "Recovery does not replay a pulse", "恢复后不重放脉冲", 0],
    ],
  },
  {
    title: ["Link loss", "断线恢复"],
    frames: [
      [0, "think", "Both displays follow Node-1", "双屏跟随 Node-1", 1],
      [3999, "hold", "Last valid frame still fresh", "上一帧尚未超时", 1],
      [4000, "idle", "No new frame for 4 s", "连续 4 秒无新状态，回到待机", 0],
      [4700, "speak", "New state received", "重连后收到新状态", 1],
      [5400, "ok", "Displays in sync", "双屏恢复同步", 2],
    ],
  },
];
