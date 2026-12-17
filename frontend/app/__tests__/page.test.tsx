import { fireEvent, render, screen } from "@testing-library/react";
import { H1A_SPECS, formatRmb } from "@/lib/h1a-specs";
import HomePage from "../page";

describe("Home page", () => {
  it("renders mission headline, honest design-stage status, and RWC-H1A specs", () => {
    render(<HomePage />);

    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Give every\s*AI a body/i);
    expect(screen.getByText(/No physical prototype yet/i)).toBeInTheDocument();
    expect(screen.getAllByText(formatRmb(H1A_SPECS.bom.totalRmb)).length).toBeGreaterThan(0);
    expect(screen.getByText(`${H1A_SPECS.dimensionsMm.height} mm`)).toBeInTheDocument();
    expect(screen.getByText(/2×5-DOF arms · 2 grippers · 2 neck · 4 wheels/)).toBeInTheDocument();
    expect(screen.getAllByText(/11\/11/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Rust Pilot/i).length).toBeGreaterThan(0);
    expect(screen.getByText("K1")).toBeInTheDocument();
    expect(screen.getByText("W-SHIM")).toBeInTheDocument();
    expect(screen.getByText("M1")).toBeInTheDocument();
    expect(screen.getByText(/All 9 KiCad 10\+ schematic projects are un-ERC/i)).toBeInTheDocument();
    expect(screen.getByText(/Distinct from H1A/i)).toBeInTheDocument();
  });

  it("switches cleanly between English and Chinese", () => {
    render(<HomePage />);

    const zhBtn = screen.getByRole("button", { name: "中文" });
    const enBtn = screen.getByRole("button", { name: "EN" });

    expect(enBtn).toHaveAttribute("aria-pressed", "true");
    fireEvent.click(zhBtn);

    expect(zhBtn).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/让每个 AI\s*拥有身体/);
    expect(screen.getByText(/尚无实物样机/)).toBeInTheDocument();

    fireEvent.click(enBtn);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(/Give every\s*AI a body/i);
  });

  it("switches RWC-H1A showcase angles via tabs and next button", () => {
    render(<HomePage />);

    const rearTab = screen.getByRole("tab", { name: "Rear 3/4" });
    fireEvent.click(rearTab);

    expect(rearTab).toHaveAttribute("aria-selected", "true");
    expect(screen.getByText(/Rear spine, E-STOP/i)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "Next view" }));
    expect(screen.getByRole("tab", { name: "Upper body" })).toHaveAttribute("aria-selected", "true");
  });
});
