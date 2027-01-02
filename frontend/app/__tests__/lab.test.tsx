import { act, fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";
import BoardLab from "../lab/BoardLab";

const click = (name: string | RegExp) =>
  fireEvent.click(screen.getByRole("button", { name }));

describe("Board lab", () => {
  beforeEach(() => window.history.replaceState(null, "", "/lab"));
  afterEach(() => vi.useRealTimers());

  it("keeps preview state while switching panels, editor, locale and the field timeout", () => {
    render(<BoardLab />);
    click("Draw an avatar");
    expect(screen.getByRole("dialog")).toBeInTheDocument();
    fireEvent.keyDown(window, { key: "Escape" });
    expect(
      screen.getByRole("button", { name: "Draw an avatar" }),
    ).toHaveFocus();
    click(/Nova$/);
    click("480 mg change detected");
    expect(screen.getByText("910 ms")).toBeInTheDocument();
    click(/Node-1$/);
    click("No heartbeat for 500 ms");
    expect(screen.getByText("DO1 · OFF")).toBeInTheDocument();
    click("中文");
    expect(screen.getByText("心跳中断 500 ms，关断输出")).toBeInTheDocument();
    expect(window.location.search).toContain("board=node1");
  });

  it("cancels playback when changing scenarios and expires the link at 4 seconds", () => {
    vi.useFakeTimers();
    render(<BoardLab />);
    click("Play");
    act(() => {
      vi.advanceTimersByTime(1600);
    });
    expect(screen.getByText("think")).toBeInTheDocument();
    click("Link loss");
    click("Next step");
    act(() => {
      vi.advanceTimersByTime(3000);
    });
    expect(screen.getByText("3999 ms")).toBeInTheDocument();
    click("Next step");
    expect(screen.getByText("4000 ms")).toBeInTheDocument();
    expect(screen.getByText("idle")).toBeInTheDocument();
  });
});
