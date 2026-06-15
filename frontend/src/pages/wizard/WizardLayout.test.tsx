import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WizardLayout } from "./WizardLayout";

describe("WizardLayout", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("renders the wizard header", () => {
    render(
      <WizardLayout currentStep="welcome" path="full">
        <div>child content</div>
      </WizardLayout>,
    );
    expect(screen.getByText("Setup Wizard")).toBeInTheDocument();
    expect(
      screen.getByText("Let's get your phone up and running"),
    ).toBeInTheDocument();
  });

  it("renders its children", () => {
    render(
      <WizardLayout currentStep="welcome" path="full">
        <div>child content</div>
      </WizardLayout>,
    );
    expect(screen.getByText("child content")).toBeInTheDocument();
  });

  it("renders the progress bar step labels for the full path", () => {
    render(
      <WizardLayout currentStep="welcome" path="full">
        <div>child</div>
      </WizardLayout>,
    );
    // Full path includes the Hardware step; "complete" is filtered out.
    expect(screen.getByText("Welcome")).toBeInTheDocument();
    expect(screen.getByText("Hardware")).toBeInTheDocument();
    expect(screen.getByText("ATA Config")).toBeInTheDocument();
    expect(screen.queryByText("Done")).not.toBeInTheDocument();
  });

  it("omits the Hardware step label for the has_hardware path", () => {
    render(
      <WizardLayout currentStep="welcome" path="has_hardware">
        <div>child</div>
      </WizardLayout>,
    );
    expect(screen.getByText("Welcome")).toBeInTheDocument();
    expect(screen.queryByText("Hardware")).not.toBeInTheDocument();
  });

  it("hides the progress bar on the complete step", () => {
    render(
      <WizardLayout currentStep="complete" path="full">
        <div>child</div>
      </WizardLayout>,
    );
    expect(screen.queryByText("Welcome")).not.toBeInTheDocument();
  });

  it("does not render a cancel button when canCancel is false", () => {
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        canCancel={false}
        onCancel={() => {}}
      >
        <div>child</div>
      </WizardLayout>,
    );
    expect(
      screen.queryByRole("button", { name: "Cancel Setup" }),
    ).not.toBeInTheDocument();
  });

  it("renders a cancel button when canCancel and onCancel are provided", () => {
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        canCancel
        onCancel={() => {}}
      >
        <div>child</div>
      </WizardLayout>,
    );
    expect(
      screen.getByRole("button", { name: "Cancel Setup" }),
    ).toBeInTheDocument();
  });

  it("calls onCancel when cancellation is confirmed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(true);

    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        canCancel
        onCancel={onCancel}
      >
        <div>child</div>
      </WizardLayout>,
    );

    await user.click(screen.getByRole("button", { name: "Cancel Setup" }));

    expect(onCancel).toHaveBeenCalledTimes(1);
  });

  it("does not call onCancel when cancellation is dismissed", async () => {
    const user = userEvent.setup();
    const onCancel = vi.fn();
    vi.spyOn(window, "confirm").mockReturnValue(false);

    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        canCancel
        onCancel={onCancel}
      >
        <div>child</div>
      </WizardLayout>,
    );

    await user.click(screen.getByRole("button", { name: "Cancel Setup" }));

    expect(onCancel).not.toHaveBeenCalled();
  });

  it("shows the cancelling label and disables the button when isCancelling", () => {
    render(
      <WizardLayout
        currentStep="welcome"
        path="full"
        canCancel
        onCancel={() => {}}
        isCancelling
      >
        <div>child</div>
      </WizardLayout>,
    );
    const button = screen.getByRole("button", { name: "Cancelling..." });
    expect(button).toBeInTheDocument();
    expect(button).toBeDisabled();
  });
});
