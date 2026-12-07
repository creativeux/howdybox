import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { ChoiceGroup } from "./ChoiceCard";

const CHOICES = [
  { value: "voicemail", title: "Voicemail", description: "Leave a message." },
  { value: "busy", title: "Busy signal" },
] as const;

describe("ChoiceGroup", () => {
  it("is a radio group with one checked choice in the tab order", () => {
    render(
      <ChoiceGroup
        label="What a caller hears after hours"
        choices={CHOICES}
        value="voicemail"
        onChange={() => {}}
      />,
    );
    expect(
      screen.getByRole("radiogroup", {
        name: "What a caller hears after hours",
      }),
    ).toBeInTheDocument();
    const voicemail = screen.getByRole("radio", { name: /Voicemail/ });
    const busy = screen.getByRole("radio", { name: "Busy signal" });
    expect(voicemail).toBeChecked();
    expect(voicemail).toHaveAttribute("tabindex", "0");
    expect(busy).not.toBeChecked();
    expect(busy).toHaveAttribute("tabindex", "-1");
  });

  it("chooses by click and by arrow key, wrapping at the ends", async () => {
    const onChange = vi.fn();
    render(
      <ChoiceGroup
        label="After hours"
        choices={CHOICES}
        value="voicemail"
        onChange={onChange}
      />,
    );
    await userEvent.click(screen.getByRole("radio", { name: "Busy signal" }));
    expect(onChange).toHaveBeenLastCalledWith("busy");

    screen.getByRole("radio", { name: /Voicemail/ }).focus();
    await userEvent.keyboard("{ArrowLeft}");
    expect(onChange).toHaveBeenLastCalledWith("busy");
    expect(screen.getByRole("radio", { name: "Busy signal" })).toHaveFocus();
  });

  it("can be reached by keyboard when no choice is made yet", async () => {
    render(
      <ChoiceGroup
        label="What a caller hears after hours"
        choices={CHOICES}
        value={"" as "busy"}
        onChange={() => {}}
      />,
    );
    await userEvent.tab();
    expect(screen.getByRole("radio", { name: /Voicemail/ })).toHaveFocus();
    expect(screen.getByRole("radio", { name: /Voicemail/ })).not.toBeChecked();
    await userEvent.tab();
    expect(document.body).toHaveFocus();
  });
});
