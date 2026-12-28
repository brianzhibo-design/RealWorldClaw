import type { Metadata } from "next";
import { ExecutionApiExperience } from "@/components/execution-api/ExecutionApiExperience";

export const metadata: Metadata = {
  title: "RWC Execution API — RealWorldClaw",
  description:
    "Unified 5-mode Physical Execution Protocol (LOCAL_EDGE, ORDER_PACK, DIRECT_API, HUMAN_WO, CONSOLIDATION_HUB), 7-stage async state machine, deterministic safety gates, 35 MCP tools, rwc-edge UNS, and RWC Node-0.",
  openGraph: {
    title: "RWC Execution API — RealWorldClaw",
    description:
      "One open-source execution control plane from code to physical atoms: 5 modes, 35 MCP tools, deterministic safety gates, and clean Open-Core boundary.",
    url: "https://realworldclaw.com/execution-api",
    siteName: "RealWorldClaw",
    type: "website",
  },
};

export default function ExecutionApiPage() {
  return <ExecutionApiExperience />;
}
