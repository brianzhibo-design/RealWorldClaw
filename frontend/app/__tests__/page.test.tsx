import { fireEvent, render, screen } from "@testing-library/react";
import { H1A_SPECS, formatRmb } from "@/lib/h1a-specs";
import HomePage from "../page";

describe("Home page", () => {
  it("renders mission headline, RWC-ORB S1, 3-mode OrbSimTheater, smooth organ-compiler, and synced specs", () => {
    const { container } = render(<HomePage />);

    // Verify RWC-ORB S1 & smooth organ-compiler renders mount, and ZERO old toy or boxy ID-v2 images appear.
    const imgSrcs = Array.from(container.querySelectorAll("img")).map((img) => img.getAttribute("src") ?? "");
    expect(imgSrcs).toContain("/orb-s1/orb_closed_sphere.jpg");
    expect(imgSrcs).toContain("/orb-s1/orb_unfolding_mid.jpg");
    expect(imgSrcs).toContain("/orb-s1/orb_open_active.jpg");
    expect(imgSrcs).toContain("/organ-compiler/organ_hero_mated.jpg");
    expect(imgSrcs).toContain("/organ-compiler/organ_gen1_vs_gen2.jpg");
    expect(imgSrcs).toContain("/organ-compiler/organ_exploded_cmf.jpg");
    expect(imgSrcs).toContain("/organ-compiler/organ_primitives_lineup.jpg");
    expect(imgSrcs.some((src) => /\/h1a\/(a_|fh_|id-v2\/)/.test(src))).toBe(false);

    // Interactive 3-mode OrbSimTheater tabs & transport controls render cleanly in EN
    expect(screen.getByRole("tab", { name: /RWC-ORB S1 Sphere Fold/i })).toHaveAttribute("aria-selected", "true");
    expect(screen.getByRole("tab", { name: /PrusaSlicer 2\.9\.4 G-Code/i })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /Screw & Click-Lock Assembly/i })).toBeInTheDocument();
    expect(screen.getByRole("slider", { name: /Simulation timeline progress/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Reset view/i })).toBeInTheDocument();
    expect(screen.getAllByText(/Real G-Code & Kinematic Simulation · Unprinted/i).length).toBeGreaterThan(0);

    // Switch to G-Code tab and verify 4 part switchers render
    fireEvent.click(screen.getByRole("tab", { name: /PrusaSlicer 2\.9\.4 G-Code/i }));
    expect(screen.getByRole("button", { name: /ORB Shell Petal/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /ORB Base Hemisphere/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /SO-101 Wrist Dock/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Gen 2 Crescent Claw/i })).toBeInTheDocument();

    // Switch to Assembly tab and verify Gen 2 / Gen 1 toggle renders
    fireEvent.click(screen.getByRole("tab", { name: /Screw & Click-Lock Assembly/i }));
    expect(screen.getByRole("button", { name: /Gen 2 Scalloped/i })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Gen 1 Smooth/i })).toBeInTheDocument();

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Hardware\s*derived by AI/i);
    expect(screen.getAllByText(/CAD Render · Unprinted/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/RWC-ORB S1/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Ø200 mm/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/232\.5 mm/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/23\.1%/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/2\.52/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/RWC-ID-CMF-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/hardware\/orb-s1/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/hardware\/render-studio/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/6\.03 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/2\.08 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/7\.32 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/9\.4 g|9\.40 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/43\.8 min/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/112°/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/212 KB/).length).toBeGreaterThan(0);
    expect(screen.getByText(/skeleton and nerves/i)).toBeInTheDocument();
    expect(screen.getByText(/No physical prototype yet/i)).toBeInTheDocument();
    expect(screen.getAllByText(formatRmb(H1A_SPECS.bom.totalRmb)).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/846 mm/).length).toBeGreaterThan(0);
    expect(screen.getByText(/2×5-DOF arms · 2 grippers · 2 neck · 4 wheels/)).toBeInTheDocument();
    expect(screen.getAllByText(/10\/10/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/2\/11/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/9\/11/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/passive-id-board/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/port-board-a/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/guard-board/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/hand-v1/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Rust Pilot/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/rust-pilot-v0\.3\.0/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/4\.54/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/8\.59/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/4\.75/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/8\.78/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/--profile so101/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/without --features serial/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/FeetechLiveController/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/rwc\.organ_trial\.v1/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/AI Physical-Organ Evolution Loop/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/hardware\/organ-compiler/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/software\/organ-loop/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/bed_cleared_confirmed/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/16 CFR Part 1262/i).length).toBeGreaterThan(0);
    expect(screen.queryByText(/real desk-arm testers welcome/i)).not.toBeInTheDocument();
    expect(screen.queryByText(/replaces the Python/i)).not.toBeInTheDocument();
    expect(screen.getAllByText(/install\.sh/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/release\.json/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/15 A \/ 25 A/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/137 \/ 139 unit tests/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/dora-rs/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/ROS 2/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/software\/bridges/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/sim-envs\/rwc_h1a_env/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Genesis v1\.7/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/rwc_h1a\.xml/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/scene_tabletop\.xml/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/OpenPI/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/MCAP v0/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/ControlLease/i).length).toBeGreaterThan(0);
    expect(screen.getByText("K1")).toBeInTheDocument();
    expect(screen.getByText("W-SHIM")).toBeInTheDocument();
    expect(screen.getByText("M1")).toBeInTheDocument();
    expect(screen.getAllByText("04-505").length).toBeGreaterThan(0);
    expect(screen.getAllByText(/0\.407°/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/RWC-MOD-ENV-1U/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/RWC-MOD-TOF-1U/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/VL53L4CD/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/3\.08 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/¥68/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/¥44/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/96 B/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/33\.96 g/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/0\.000 mm³/).length).toBeGreaterThan(0);
    expect(screen.getByText(/Start with zero hardware/i)).toBeInTheDocument();
    expect(screen.getByText(/Progressive entry ladder/i)).toBeInTheDocument();
    expect(screen.getAllByText(/~¥450/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/STAGE0A_SHOPPING_AND_TEST_PACK\.md/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/analyze_drop_test\.py/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/~¥1,350/)).toBeInTheDocument();
    expect(screen.getAllByText(/POWER-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/3S2P 21700/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/108 Wh/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/3\.51 h/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/1\.48 h/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/0\.76 h/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/TRADEOFF-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/SENSE-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/STATUS-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/CONVENTIONS-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/DFM-READINESS-001/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/704 N/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/44\.7 g/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/LeRobot v3\.0\/v2\.0/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Robot smell & taste/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Actively developed/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/3 low-cost physical prototyping ramps/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/AGENTS\.md/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/AGENT_TASKS\.json/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/18 open tasks/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/scripts\/agent_pr_gate\.py/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/plugins\/antigravity/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\/llms\.txt/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/\/llms-full\.txt/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/skills\/rwc-contributor\/SKILL\.md/i)).toBeInTheDocument();
    expect(screen.getByText(/Distinct from H1A/i)).toBeInTheDocument();
  });

  it("switches cleanly between English and Chinese without bilingual mixing", () => {
    const { container } = render(<HomePage />);

    const zhBtn = screen.getByRole("button", { name: "中文" });
    const enBtn = screen.getByRole("button", { name: "EN" });

    expect(enBtn).toHaveAttribute("aria-pressed", "true");
    // Pure English mode: zero CJK characters outside the "中文" language toggle button.
    const enTextWithoutToggle = (container.textContent ?? "").replace("中文", "");
    expect(enTextWithoutToggle).not.toMatch(/[\u4e00-\u9fff]/);

    fireEvent.click(zhBtn);

    expect(zhBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/由 AI 自主衍生的\s*物理形态/);
    expect(screen.getByText(/以 AI 为大脑/)).toBeInTheDocument();
    expect(screen.getAllByText(/尚无实物样机/).length).toBeGreaterThan(0);
    expect(screen.getByText(/零硬件 30 秒上手/)).toBeInTheDocument();
    expect(screen.getByText(/四级渐进上手阶梯/)).toBeInTheDocument();
    expect(screen.getByText(/磁吸外挂参考模块/)).toBeInTheDocument();
    expect(screen.getByText(/打样实测与开源协作（硬件开发者与 AI Agent）/)).toBeInTheDocument();
    expect(screen.getByText(/3 条低成本实物打样起手路径/)).toBeInTheDocument();
    expect(screen.getAllByText(/AI 物理器官演化闭环/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/零松散磁铁/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/16 CFR Part 1262/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/18 项开放任务/).length).toBeGreaterThan(0);
    expect(screen.getByText(/制造、装配与球体折叠 3D 实时仿真剧场/)).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /RWC-ORB S1 球体展开/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /PrusaSlicer 2\.9\.4 真实切片/ })).toBeInTheDocument();
    expect(screen.getByRole("tab", { name: /螺钉与燕尾快换装配/ })).toBeInTheDocument();
    expect(screen.getAllByText(/实体桌面舵机/).length).toBeGreaterThan(0);
    expect(screen.queryByText(/欢迎实机测试/)).not.toBeInTheDocument();
    expect(screen.queryByText(/实测 rwc-pilot v0\.3\.0 --profile so101/)).not.toBeInTheDocument();
    // Pure Chinese mode: zero stacked English marketing taglines.
    expect(container.textContent ?? "").not.toMatch(/Hardware derived by AI/i);
    expect(container.textContent ?? "").not.toMatch(/Open modular hardware/i);

    fireEvent.click(enBtn);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Hardware\s*derived by AI/i);
  });

  it("switches RWC-ORB S1 & Organ Compiler showcase views via tabs and next button", () => {
    render(<HomePage />);

    const openTab = screen.getByRole("tab", { name: "Active Reach" });
    fireEvent.click(openTab);

    expect(openTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(/5-DOF Active Reach & Target Grasp/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Next view" }));
    expect(screen.getByRole("tab", { name: "Exploded Dock" })).toHaveAttribute("aria-selected", "true");
  });
});
