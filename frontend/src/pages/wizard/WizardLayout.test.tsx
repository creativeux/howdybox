import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { WizardLayout } from "./WizardLayout";

describe("WizardLayout", () => {
  it("renders its children in the page's main region", () => {
    render(
      <WizardLayout currentStep="welcome" path="full">
        <div>child content</div>
      </WizardLayout>,
    );
    expect(
      within(screen.getByRole("main")).getByText("child content"),
    ).toBeInTheDocument();
  });

  it("leaves the page header and heading to the shell and the step", () => {
    render(
      <WizardLayout currentStep="welcome" path="full">
        <h1>Step heading</h1>
      </WizardLayout>,
    );
    expect(screen.queryByRole("banner")).not.toBeInTheDocument();
    expect(screen.getAllByRole("heading")).toHaveLength(1);
  });

  it("names the current step and the next one on the full path", () => {
    render(
      <WizardLayout currentStep="account_connection" path="full">
        <div />
      </WizardLayout>,
    );
    const progress = screen.getByRole("group", { name: "Setup progress" });
    expect(within(progress).getByText("Step 2 of 9")).toBeInTheDocument();
    expect(within(progress).getByText("Account")).toBeInTheDocument();
    expect(within(progress).getByText("Next: Hardware")).toBeInTheDocument();
  });

  it("skips the Hardware step on the has_hardware path", () => {
    render(
      <WizardLayout currentStep="account_connection" path="has_hardware">
        <div />
      </WizardLayout>,
    );
    const progress = screen.getByRole("group", { name: "Setup progress" });
    expect(within(progress).getByText("Step 2 of 8")).toBeInTheDocument();
    expect(within(progress).getByText("Next: Phone line")).toBeInTheDocument();
    expect(screen.queryByText(/Hardware/)).not.toBeInTheDocument();
  });

  it("hides progress on the complete step", () => {
    render(
      <WizardLayout currentStep="complete" path="full">
        <div />
      </WizardLayout>,
    );
    expect(
      screen.queryByRole("group", { name: "Setup progress" }),
    ).not.toBeInTheDocument();
  });

  it("does not render a cancel button when canCancel is false", () => {
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        onCancel={() => {}}
        canCancel={false}
      >
        <div />
      </WizardLayout>,
    );
    expect(
      screen.queryByRole("button", { name: "Cancel setup" }),
    ).not.toBeInTheDocument();
  });

  it("does not render a cancel button without onCancel", () => {
    render(
      <WizardLayout currentStep="welcome" path="full" canCancel>
        <div />
      </WizardLayout>,
    );
    expect(
      screen.queryByRole("button", { name: "Cancel setup" }),
    ).not.toBeInTheDocument();
  });

  it("asks before cancelling and says what will be discarded", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        onCancel={onCancel}
        canCancel
      >
        <div />
      </WizardLayout>,
    );

    await user.click(screen.getByRole("button", { name: "Cancel setup" }));

    const dialog = screen.getByRole("alertdialog", { name: "Cancel setup?" });
    expect(
      within(dialog).getByText(/Your progress will be discarded/),
    ).toBeInTheDocument();
    expect(within(dialog).getByText(/phone line/)).toBeInTheDocument();
    expect(onCancel).not.toHaveBeenCalled();
  });

  it("calls onCancel when cancellation is confirmed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        onCancel={onCancel}
        canCancel
      >
        <div />
      </WizardLayout>,
    );

    await user.click(screen.getByRole("button", { name: "Cancel setup" }));
    await user.click(
      within(screen.getByRole("alertdialog")).getByRole("button", {
        name: "Cancel setup",
      }),
    );

    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("does not call onCancel when the dialog is dismissed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        onCancel={onCancel}
        canCancel
      >
        <div />
      </WizardLayout>,
    );

    await user.click(screen.getByRole("button", { name: "Cancel setup" }));
    await user.click(screen.getByRole("button", { name: "Keep going" }));

    expect(onCancel).not.toHaveBeenCalled();
    expect(screen.queryByRole("alertdialog")).not.toBeInTheDocument();
  });

  it("shows the cancelling label and disables the button when isCancelling", () => {
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        onCancel={() => {}}
        canCancel
        isCancelling
      >
        <div />
      </WizardLayout>,
    );
    expect(screen.getByRole("button", { name: "Cancelling…" })).toBeDisabled();
  });
});
