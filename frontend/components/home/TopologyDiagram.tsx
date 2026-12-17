import type { Locale } from "./home-copy";

export function TopologyDiagram({ locale }: { locale: Locale }) {
  const isZh = locale === "zh";

  return (
    <svg
      viewBox="0 0 760 228"
      className="block w-full h-auto"
      role="img"
      aria-label={
        isZh
          ? "RWC-H1A 系统拓扑图：树莓派 5 通过 USB 连接四口核心板 H 版，分别接颈部、左右肩部与腰部 H 型接口"
          : "RWC-H1A topology diagram: Raspberry Pi 5 connected over USB to 4-port Core Board H, branching to neck, right shoulder, left shoulder, and waist H-interface ports"
      }
    >
      {/* Subtle architectural sheet frame */}
      <rect x="0.5" y="0.5" width="759" height="227" rx="3" fill="#fbfaf6" stroke="#d8d5cb" />

      {/* Horizontal / vertical routing traces */}
      <g fill="none" stroke="#16171a" strokeWidth="1.25">
        {/* Host <-> Core Board H */}
        <line x1="168" y1="114" x2="218" y2="114" />
        {/* Core Board H bus spine */}
        <line x1="398" y1="114" x2="428" y2="114" />
        <line x1="428" y1="36" x2="428" y2="192" />
        {/* 4 main ports */}
        <line x1="428" y1="36" x2="462" y2="36" />
        <line x1="428" y1="88" x2="462" y2="88" />
        <line x1="428" y1="140" x2="462" y2="140" />
        <line x1="428" y1="192" x2="462" y2="192" />
      </g>

      {/* Wrist sub-port links (parent-gated, teal accent) */}
      <g fill="none" stroke="#0b7278" strokeWidth="1.25" strokeDasharray="3 3">
        <line x1="600" y1="88" x2="628" y2="88" />
        <line x1="600" y1="140" x2="628" y2="140" />
      </g>

      {/* H-interface junction dots */}
      <g fill="#0b7278">
        <circle cx="462" cy="36" r="3.2" />
        <circle cx="462" cy="88" r="3.2" />
        <circle cx="462" cy="140" r="3.2" />
        <circle cx="462" cy="192" r="3.2" />
        <circle cx="628" cy="88" r="2.8" />
        <circle cx="628" cy="140" r="2.8" />
      </g>

      {/* USB link label */}
      <text
        x="193"
        y="104"
        textAnchor="middle"
        fontSize="10.5"
        fontFamily="var(--font-mono), monospace"
        fill="#5f636b"
      >
        USB
      </text>

      {/* Host node */}
      <g>
        <rect x="20" y="76" width="148" height="76" rx="2" fill="#f5f4ef" stroke="#16171a" strokeWidth="1.25" />
        <text x="34" y="102" fontSize="12.5" fontWeight="600" fill="#16171a" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "树莓派 5" : "Raspberry Pi 5"}
        </text>
        <text x="34" y="121" fontSize="10.5" fill="#43464d" fontFamily="var(--font-mono), monospace">
          rwc-robotd
        </text>
        <text x="34" y="137" fontSize="10.5" fill="#5f636b" fontFamily="var(--font-mono), monospace">
          CLI · MCP · LAN
        </text>
      </g>

      {/* Core Board H node */}
      <g>
        <rect x="218" y="64" width="180" height="100" rx="2" fill="#16171a" />
        <rect x="218" y="64" width="180" height="4" fill="#2aa69e" />
        <text x="234" y="92" fontSize="13" fontWeight="600" fill="#fbfaf6" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "核心板 H 版" : "Core Board H"}
        </text>
        <text x="234" y="111" fontSize="10.5" fill="#c9ccc7" fontFamily="var(--font-mono), monospace">
          ESP32-S3 · 4 H-ports
        </text>
        <text x="234" y="130" fontSize="10" fill="#9ea3a9" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "1-Wire 识别 · 分口限流" : "1-Wire ID · per-port eFuse"}
        </text>
        <text x="234" y="146" fontSize="10" fill="#9ea3a9" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "E-STOP · 3S3P 11.1 V" : "E-STOP · 3S3P 11.1 V"}
        </text>
      </g>

      {/* Port 0: Neck / Head */}
      <g>
        <rect x="462" y="16" width="138" height="40" rx="2" fill="#f5f4ef" stroke="#d8d5cb" />
        <text x="474" y="33" fontSize="10.5" fontFamily="var(--font-mono), monospace" fill="#0b7278">
          P0 · {isZh ? "颈口" : "NECK"}
        </text>
        <text x="474" y="48" fontSize="11.5" fontWeight="500" fill="#16171a" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "头部 · 2.8″ 屏" : "Head · 2.8″ LCD"}
        </text>
      </g>

      {/* Port 1: Right Shoulder / Arm */}
      <g>
        <rect x="462" y="68" width="138" height="40" rx="2" fill="#f5f4ef" stroke="#d8d5cb" />
        <text x="474" y="85" fontSize="10.5" fontFamily="var(--font-mono), monospace" fill="#0b7278">
          P1 · {isZh ? "右肩" : "R-SHDR"}
        </text>
        <text x="474" y="100" fontSize="11.5" fontWeight="500" fill="#16171a" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "右臂 · 5 自由度" : "Right arm · 5-DOF"}
        </text>
      </g>

      {/* Port 4: Right Wrist */}
      <g>
        <rect x="628" y="68" width="112" height="40" rx="2" fill="#e3f0ef" stroke="#b3d4d1" />
        <text x="639" y="85" fontSize="10" fontFamily="var(--font-mono), monospace" fill="#095a5f">
          P4 · {isZh ? "右腕" : "WRIST"}
        </text>
        <text x="639" y="100" fontSize="11" fontWeight="500" fill="#16171a" fontFamily="var(--font-mono), monospace">
          P1/V1/T1/G1
        </text>
      </g>

      {/* Port 2: Left Shoulder / Arm */}
      <g>
        <rect x="462" y="120" width="138" height="40" rx="2" fill="#f5f4ef" stroke="#d8d5cb" />
        <text x="474" y="137" fontSize="10.5" fontFamily="var(--font-mono), monospace" fill="#0b7278">
          P2 · {isZh ? "左肩" : "L-SHDR"}
        </text>
        <text x="474" y="152" fontSize="11.5" fontWeight="500" fill="#16171a" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "左臂 · 5 自由度" : "Left arm · 5-DOF"}
        </text>
      </g>

      {/* Port 5: Left Wrist */}
      <g>
        <rect x="628" y="120" width="112" height="40" rx="2" fill="#e3f0ef" stroke="#b3d4d1" />
        <text x="639" y="137" fontSize="10" fontFamily="var(--font-mono), monospace" fill="#095a5f">
          P5 · {isZh ? "左腕" : "WRIST"}
        </text>
        <text x="639" y="152" fontSize="11" fontWeight="500" fill="#16171a" fontFamily="var(--font-mono), monospace">
          P1/V1/T1/G1
        </text>
      </g>

      {/* Port 3: Waist / Base */}
      <g>
        <rect x="462" y="172" width="138" height="40" rx="2" fill="#f5f4ef" stroke="#d8d5cb" />
        <text x="474" y="189" fontSize="10.5" fontFamily="var(--font-mono), monospace" fill="#0b7278">
          P3 · {isZh ? "腰口" : "WAIST"}
        </text>
        <text x="474" y="204" fontSize="11.5" fontWeight="500" fill="#16171a" fontFamily="var(--font-sans), sans-serif">
          {isZh ? "四轮全向底盘" : "4-wheel X-omni"}
        </text>
      </g>

      {/* Compact legend at bottom-left */}
      <g>
        <circle cx="26" cy="198" r="3" fill="#0b7278" />
        <text x="36" y="202" fontSize="10.5" fill="#5f636b" fontFamily="var(--font-mono), monospace">
          {isZh ? "H 型接口 · 15 针 · 磁吸 + 机械锁" : "H-interface · 15-pin · latch + mag"}
        </text>
        <line x1="26" y1="214" x2="44" y2="214" stroke="#0b7278" strokeWidth="1.25" strokeDasharray="3 3" />
        <text x="50" y="217" fontSize="10.5" fill="#5f636b" fontFamily="var(--font-mono), monospace">
          {isZh ? "经父口门控的腕部子口" : "Parent-gated wrist sub-port"}
        </text>
      </g>
    </svg>
  );
}
