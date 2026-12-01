import React from "react";
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { RbacDeniedModal } from "../ui";

describe("RbacDeniedModal", () => {
  it("renders alertdialog with authorized role guidance and handles dismissal", () => {
    const onClose = vi.fn();
    render(
      <RbacDeniedModal
        open={true}
        onClose={onClose}
        message="Due to role-based access, you can't do this. Contact the authorized account."
        authorizedRoles="FINANCE, ADMIN"
        reason="Only Finance or Admin can edit Client TRN & billing terms."
      />
    );

    const dialog = screen.getByRole("alertdialog");
    expect(dialog).toBeTruthy();
    expect(screen.getByText("Role-Based Access Restricted")).toBeTruthy();
    expect(screen.getByText("FINANCE, ADMIN")).toBeTruthy();
    expect(screen.getByText(/Only Finance or Admin/i)).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Understood" }));
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("renders nothing when closed", () => {
    const { container } = render(
      <RbacDeniedModal open={false} onClose={() => {}} message="Blocked" />
    );
    expect(container.firstChild).toBeNull();
  });
});
