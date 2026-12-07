import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { Field } from "./Field";

describe("Field", () => {
  it("ties the label and the help text to the input", async () => {
    const onChange = vi.fn();
    render(
      <Field
        label="Street address"
        help="Where the phone is plugged in."
        onChange={onChange}
      />,
    );
    const input = screen.getByLabelText("Street address");
    expect(input).toHaveAccessibleDescription("Where the phone is plugged in.");
    expect(input).not.toHaveAttribute("aria-invalid");
    await userEvent.type(input, "1");
    expect(onChange).toHaveBeenCalled();
  });

  it("marks the input invalid and announces the error in place of help", () => {
    render(
      <Field
        label="ZIP"
        help="Five digits."
        error="Enter a 5-digit ZIP."
        mono
      />,
    );
    const input = screen.getByLabelText("ZIP");
    expect(input).toHaveAttribute("aria-invalid", "true");
    expect(input).toHaveClass("hb-mono");
    expect(screen.getByRole("alert")).toHaveTextContent("Enter a 5-digit ZIP.");
    expect(screen.queryByText("Five digits.")).not.toBeInTheDocument();
  });
});
