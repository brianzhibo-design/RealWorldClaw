import { fireEvent, render, screen } from "@testing-library/react";
import ExecutionApiPage from "../execution-api/page";

describe("Execution API page", () => {
  it("renders 5-mode execution protocol, safety gates, 35 MCP tools, and clean Open-Core boundary", () => {
    const { container } = render(<ExecutionApiPage />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /One execution API\s*from code to physical atoms/i,
    );
    expect(screen.getAllByText(/LOCAL_EDGE/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/ORDER_PACK/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/DIRECT_API/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/HUMAN_WO/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/CONSOLIDATION_HUB/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/cn_consolidation_hub/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/35 Tools/i).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/RWC Node-0/i).length).toBeGreaterThan(0);
    expect(screen.getByText(/Open-Source RWC Execution Core/i)).toBeInTheDocument();
    expect(screen.getByText(/Managed Cloud & Fulfillment Gateway/i)).toBeInTheDocument();

    // Public repo neutrality & clean Open-Core guardrails
    const bodyText = (container.textContent ?? "").toLowerCase();
    expect(bodyText).not.toContain(["xe", "lect"].join(""));
    expect(bodyText).not.toMatch(/5%–10%|10%–15%/);
  });

  it("switches interactively across execution modes and request/response tabs", () => {
    render(<ExecutionApiPage />);

    const hubTab = screen.getByRole("tab", { name: /CONSOLIDATION_HUB/i });
    fireEvent.click(hubTab);
    expect(hubTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getAllByText(/fab_plan_consolidation/).length).toBeGreaterThan(0);

    const responseBtn = screen.getByRole("button", { name: "Receipt Schema" });
    fireEvent.click(responseBtn);
    expect(responseBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByText(/special_rf_compliance_air/)).toBeInTheDocument();
  });

  it("switches cleanly between pure English and pure Chinese modes", () => {
    const { container } = render(<ExecutionApiPage />);

    const zhBtn = screen.getByRole("button", { name: "中文" });
    const enBtn = screen.getByRole("button", { name: "EN" });

    expect(enBtn).toHaveAttribute("aria-pressed", "true");
    const enTextWithoutToggle = (container.textContent ?? "").replace("中文", "");
    expect(enTextWithoutToggle).not.toMatch(/[\u4e00-\u9fff]/);

    fireEvent.click(zhBtn);
    expect(zhBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /一套统一执行 API，\s*打通代码到物理实物。/,
    );
    expect(screen.getByText(/RWC 开源物理执行核心/)).toBeInTheDocument();
    expect(screen.getByText(/托管云端与跨境履约网关/)).toBeInTheDocument();

    fireEvent.click(enBtn);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      /One execution API\s*from code to physical atoms/i,
    );
  });
});
