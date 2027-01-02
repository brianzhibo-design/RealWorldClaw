import type { Metadata } from "next";
import BoardLab from "./BoardLab";

export const metadata: Metadata = {
  title: "Board lab · Node-1, Nova & Prism",
  description:
    "Explore the EVT3 reference designs, try a simulated Codex session and draw a custom glass avatar in your browser.",
  openGraph: {
    title: "RealWorldClaw · Board lab",
    url: "https://realworldclaw.com/lab",
  },
};

export default function LabPage() {
  return <BoardLab />;
}
