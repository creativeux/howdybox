import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { describe, expect, it } from "vitest";
import { Avatar } from "./Avatar";
import { Button, ButtonLink } from "./Button";
import { Card, SectionLabel } from "./Card";
import { CheckLine, CheckStep } from "./CheckLine";
import { EmptyState } from "./EmptyState";
import { HealthLine } from "./HealthLine";
import { Icon } from "./Icon";
import { IconDisc, KeyValueRow, List, ListRow } from "./ListRow";
import { Logo } from "./Logo";
import { Notice } from "./Notice";
import { PhoneNumber } from "./PhoneNumber";
import { StatusBadge } from "./StatusBadge";
import { Stepper } from "./Stepper";

describe("Icon", () => {
  it("is hidden from assistive technology and sized by prop", () => {
    const { container } = render(<Icon name="check" size={14} />);
    const svg = container.querySelector("svg")!;
    expect(svg).toHaveAttribute("aria-hidden", "true");
    expect(svg).toHaveAttribute("width", "14");
    expect(svg).toHaveAttribute("data-icon", "check");
  });
});

describe("Logo", () => {
  it("names the wordmark once", () => {
    render(<Logo />);
    expect(screen.getByRole("img", { name: "HowdyBox" })).toBeInTheDocument();
  });

  it("names the mark", () => {
    render(<Logo variant="mark" />);
    expect(screen.getByRole("img", { name: "HowdyBox" })).toBeInTheDocument();
  });
});

describe("Button", () => {
  it("is a plain button by default, so it never submits a form by accident", () => {
    render(<Button>Add someone</Button>);
    const button = screen.getByRole("button", { name: "Add someone" });
    expect(button).toHaveAttribute("type", "button");
    expect(button).toHaveClass("hb-btn", "hb-btn-secondary");
  });

  it("applies the variant and block width", () => {
    render(
      <Button variant="primary" block>
        Save
      </Button>,
    );
    expect(screen.getByRole("button")).toHaveClass(
      "hb-btn-primary",
      "fa-block",
    );
  });

  it("renders a link that looks like a button", () => {
    render(
      <MemoryRouter>
        <ButtonLink to="/setup" variant="primary">
          Continue setup
        </ButtonLink>
      </MemoryRouter>,
    );
    const link = screen.getByRole("link", { name: "Continue setup" });
    expect(link).toHaveAttribute("href", "/setup");
    expect(link).toHaveClass("hb-btn-primary");
  });
});

describe("Card and SectionLabel", () => {
  it("keeps extra classes", () => {
    render(<Card className="extra">Body</Card>);
    expect(screen.getByText("Body")).toHaveClass("hb-card", "extra");
  });

  it("labels a section with a heading", () => {
    render(<SectionLabel>Recent calls</SectionLabel>);
    expect(
      screen.getByRole("heading", { level: 2, name: "Recent calls" }),
    ).toBeInTheDocument();
  });
});

describe("StatusBadge", () => {
  it("pairs the tone's icon with the word", () => {
    const { container } = render(
      <StatusBadge tone="warning">Check 911</StatusBadge>,
    );
    expect(screen.getByText("Check 911")).toHaveClass("hb-badge-warning");
    expect(container.querySelector("svg")).toHaveAttribute(
      "data-icon",
      "alert",
    );
  });

  it("accepts an icon override", () => {
    const { container } = render(
      <StatusBadge tone="info" icon="progress">
        Checking
      </StatusBadge>,
    );
    expect(container.querySelector("svg")).toHaveAttribute(
      "data-icon",
      "progress",
    );
  });
});

describe("Notice", () => {
  it("is a status by default and an alert when it reports danger", () => {
    const { rerender } = render(<Notice title="Saved.">Details</Notice>);
    expect(screen.getByRole("status")).toHaveTextContent("Saved.Details");
    rerender(<Notice tone="danger" title="That didn't save." />);
    expect(screen.getByRole("alert")).toHaveTextContent("That didn't save.");
  });
});

describe("HealthLine", () => {
  it("is one calm line when the phone works", () => {
    render(<HealthLine title="Your phone is ready to use." />);
    const line = screen.getByRole("status");
    expect(line).toHaveTextContent("Your phone is ready to use.");
    expect(line).not.toHaveClass("fa-problem");
  });

  it("becomes an alert block with detail and one action when it does not", () => {
    render(
      <HealthLine
        tone="danger"
        title="The phone isn't connected."
        detail="Calls won't ring."
        action={<button>See how to fix it</button>}
      />,
    );
    const block = screen.getByRole("alert");
    expect(block).toHaveClass("hb-health-danger", "fa-problem");
    expect(block).toHaveTextContent("Calls won't ring.");
    expect(
      screen.getByRole("button", { name: "See how to fix it" }),
    ).toBeInTheDocument();
  });
});

describe("List rows", () => {
  it("renders a static row", () => {
    render(
      <List>
        <ListRow
          leading={
            <IconDisc tone="missed">
              <Icon name="call-missed" />
            </IconDisc>
          }
          title="Mom"
          subtitle="Incoming · missed"
          trailing={<span>8:05 AM</span>}
        />
      </List>,
    );
    expect(screen.getByText("Mom")).toBeInTheDocument();
    expect(screen.getByText("Incoming · missed")).toBeInTheDocument();
    expect(screen.getByText("8:05 AM")).toBeInTheDocument();
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
  });

  it("renders a whole-row link when given a destination", () => {
    render(
      <MemoryRouter>
        <ListRow to="/settings/family" title="Family" subtitle="3 members" />
      </MemoryRouter>,
    );
    expect(screen.getByRole("link", { name: /Family/ })).toHaveAttribute(
      "href",
      "/settings/family",
    );
  });

  it("renders a labelled fact", () => {
    render(
      <KeyValueRow label="Phone carrier" trailing={<span>Connected</span>}>
        VoIP.ms
      </KeyValueRow>,
    );
    expect(screen.getByText("Phone carrier")).toBeInTheDocument();
    expect(screen.getByText("VoIP.ms")).toBeInTheDocument();
    expect(screen.getByText("Connected")).toBeInTheDocument();
  });
});

describe("Stepper", () => {
  it("says the step in words and marks progress", () => {
    const { container } = render(
      <Stepper
        total={9}
        current={7}
        label="911 address"
        nextLabel="Test call"
      />,
    );
    expect(screen.getByRole("group", { name: "Setup progress" })).toBeVisible();
    expect(screen.getByText("Step 7 of 9")).toBeInTheDocument();
    expect(screen.getByText("911 address")).toBeInTheDocument();
    expect(screen.getByText("Next: Test call")).toBeInTheDocument();
    expect(container.querySelectorAll("li.done")).toHaveLength(6);
    expect(container.querySelectorAll("li.now")).toHaveLength(1);
    expect(container.querySelectorAll("li")).toHaveLength(9);
  });
});

describe("Avatar", () => {
  it("shows up to two initials", () => {
    render(<Avatar name="Sam del Rivera" />);
    expect(screen.getByText("SD")).toBeInTheDocument();
  });

  it("shows the picture when there is one", () => {
    const { container } = render(
      <Avatar name="Sam Rivera" imageUrl="https://example.com/a.png" />,
    );
    expect(container.querySelector("img")).toHaveAttribute(
      "src",
      "https://example.com/a.png",
    );
  });
});

describe("PhoneNumber", () => {
  it("formats the number and offers a copy button only when asked", () => {
    const { rerender } = render(<PhoneNumber value="3035550142" />);
    expect(screen.getByText("+1 (303) 555-0142")).toBeInTheDocument();
    expect(screen.queryByRole("button")).not.toBeInTheDocument();
    rerender(<PhoneNumber value="3035550142" copyable />);
    expect(
      screen.getByRole("button", { name: "Copy phone number" }),
    ).toBeInTheDocument();
  });
});

describe("CheckLine", () => {
  it("shows the finding, what it means and what to try", () => {
    const { container } = render(
      <CheckLine
        tone="danger"
        title="The adapter isn't connected."
        detail="Calls won't ring."
      >
        <CheckStep>Check that the adapter is plugged in.</CheckStep>
      </CheckLine>,
    );
    expect(container.firstChild).toHaveClass("fa-check-danger");
    expect(screen.getByText("The adapter isn't connected.")).toBeVisible();
    expect(screen.getByText("Calls won't ring.")).toBeVisible();
    expect(
      screen.getByText("Check that the adapter is plugged in."),
    ).toHaveClass("fa-step");
  });
});

describe("EmptyState", () => {
  it("has a title, an explanation and an action", () => {
    render(
      <EmptyState
        icon="phone"
        title="No calls yet"
        action={<button>Refresh</button>}
      >
        Every call will show up here.
      </EmptyState>,
    );
    expect(
      screen.getByRole("heading", { name: "No calls yet" }),
    ).toBeInTheDocument();
    expect(screen.getByText("Every call will show up here.")).toBeVisible();
    expect(screen.getByRole("button", { name: "Refresh" })).toBeVisible();
  });
});
