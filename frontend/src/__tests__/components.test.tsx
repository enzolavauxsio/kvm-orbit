import "@testing-library/jest-dom/vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ConfirmSensitiveModal } from "../components/ConfirmSensitiveModal";
import { StatusBadge } from "../components/StatusBadge";

afterEach(() => {
  cleanup();
});

describe("StatusBadge", () => {
  it("renders running and error states with expected badge classes", () => {
    const { rerender } = render(<StatusBadge value="running" />);
    expect(screen.getByText("running").closest("span")).toHaveClass("badge", "badge-success");

    rerender(<StatusBadge value="critical" />);
    expect(screen.getByText("critical").closest("span")).toHaveClass("badge", "badge-danger");

    rerender(<StatusBadge value="warning" />);
    expect(screen.getByText("warning").closest("span")).toHaveClass("badge", "badge-warning");
  });
});

describe("ConfirmSensitiveModal", () => {
  it("keeps confirm button disabled until targetName matches exactly", async () => {
    const onConfirm = vi.fn().mockResolvedValue(undefined);
    const onCancel = vi.fn();

    render(
      <ConfirmSensitiveModal
        title="Supprimer la VM"
        description="Action irréversible"
        targetName="deb12-prod"
        actionLabel="Supprimer"
        showDeleteStorage={true}
        onConfirm={onConfirm}
        onCancel={onCancel}
      />
    );

    const submitBtn = screen.getByRole("button", { name: "Supprimer" });
    expect(submitBtn).toBeDisabled();

    const input = screen.getByPlaceholderText("deb12-prod");
    fireEvent.change(input, { target: { value: "deb12" } });
    expect(submitBtn).toBeDisabled();

    fireEvent.change(input, { target: { value: "deb12-prod" } });
    expect(submitBtn).toBeEnabled();

    const checkbox = screen.getByRole("checkbox");
    fireEvent.click(checkbox);
    fireEvent.click(submitBtn);

    await waitFor(() => {
      expect(onConfirm).toHaveBeenCalledWith("deb12-prod", true);
    });
  });
});
