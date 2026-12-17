import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { SLOW_AFTER_MS } from "../../hooks/useSlow";
import { NumberStep } from "./NumberStep";

const mockLocations = {
  country: "US",
  locations: [
    { value: "CO", label: "Colorado" },
    { value: "CA", label: "California" },
  ],
};

const mockRateCenters = {
  rate_centers: [
    { value: "DENVER", label: "Denver" },
    { value: "BOULDER", label: "Boulder" },
  ],
};

const mockNumbers = {
  numbers: [
    {
      did: "3035551234",
      display_number: "(303) 555-1234",
      rate_center: "DENVER",
      per_minute_monthly: "0.85",
      per_minute_rate: "0.01",
      flat_monthly: "8.95",
      flat_rate: "0.00",
      setup_fee: "0.00",
      sms_capable: true,
    },
    {
      did: "3035555678",
      display_number: "(303) 555-5678",
      rate_center: "DENVER",
      per_minute_monthly: "0.85",
      per_minute_rate: "0.01",
      flat_monthly: "8.95",
      flat_rate: "0.00",
      setup_fee: "0.00",
      sms_capable: false,
    },
  ],
  total: 2,
};

function renderNumberStep(
  askForName = false,
  props: Partial<React.ComponentProps<typeof NumberStep>> = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <MemoryRouter>
        <NumberStep askForName={askForName} {...props} />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

describe("NumberStep", () => {
  beforeEach(() => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockImplementation((url: string) => {
        let data: unknown = mockLocations;
        if (url.includes("rate-centers")) {
          data = mockRateCenters;
        } else if (url.includes("available-numbers")) {
          data = mockNumbers;
        } else if (url.includes("purchase-number")) {
          data = { did: "3035551234", sub_account: "kitchen_100000" };
        }
        return Promise.resolve({
          ok: true,
          json: () => Promise.resolve(data),
        });
      }),
    );
  });

  afterEach(() => {
    vi.restoreAllMocks();
  });

  /** Drive the location picker far enough that the numbers grid renders. */
  async function pickRateCenter(user: ReturnType<typeof userEvent.setup>) {
    await waitFor(() => {
      expect(screen.getByText("Colorado")).toBeInTheDocument();
    });
    await user.selectOptions(screen.getByLabelText("State"), "CO");
    await waitFor(() => {
      expect(screen.getByLabelText("City or area")).toBeInTheDocument();
    });
    await user.selectOptions(screen.getByLabelText("City or area"), "DENVER");
  }

  function purchaseCall() {
    const fetchMock = fetch as unknown as ReturnType<typeof vi.fn>;
    return fetchMock.mock.calls.find((c) =>
      String(c[0]).includes("purchase-number"),
    );
  }

  describe("started on an area, with the billing type fixed", () => {
    const managed = {
      initialArea: { location: "CO", city: "denver" },
      areaLabel: "Near your address",
      fixedBillingType: "per_minute",
    } as const;

    it("goes straight to that area's numbers, without prices", async () => {
      const user = userEvent.setup();
      const { container } = renderNumberStep(false, managed);
      expect(await screen.findByText("(303) 555-1234")).toBeInTheDocument();
      expect(screen.getByText("Near your address")).toBeInTheDocument();
      expect(container.textContent).not.toContain("$");

      await user.click(screen.getByText("(303) 555-1234"));
      expect(screen.queryByRole("radiogroup", { name: "Billing" })).toBeNull();
      expect(container.textContent).not.toContain("$");
      await user.click(screen.getByRole("button", { name: "Get this number" }));
      expect(JSON.parse(purchaseCall()![1].body)).toMatchObject({
        did: "3035551234",
        billing_type: "per_minute",
      });
    });

    it("asks for the city when the address's is not listed", async () => {
      renderNumberStep(false, {
        ...managed,
        initialArea: { location: "CO", city: "Sampleville" },
      });
      expect(await screen.findByText("Denver")).toBeInTheDocument();
      expect(screen.getByLabelText("City or area")).toHaveValue("");
      expect(screen.getByLabelText("State")).toHaveValue("CO");
    });

    it("lets the area be changed", async () => {
      const user = userEvent.setup();
      renderNumberStep(false, managed);
      await user.click(await screen.findByRole("button", { name: "Change" }));
      await user.selectOptions(screen.getByLabelText("State"), "CA");
      expect(await screen.findByLabelText("City or area")).toHaveValue("");
    });
  });

  it("renders country toggle with US selected", () => {
    renderNumberStep();
    expect(screen.getByRole("radio", { name: "United States" })).toBeChecked();
    expect(screen.getByRole("radio", { name: "Canada" })).toBeInTheDocument();
  });

  it("renders state selector label", () => {
    renderNumberStep();
    expect(screen.getByLabelText("State")).toBeInTheDocument();
  });

  it("loads locations into the dropdown", async () => {
    renderNumberStep();
    await waitFor(() => {
      expect(screen.getByText("Colorado")).toBeInTheDocument();
    });
    expect(screen.getByText("California")).toBeInTheDocument();
  });

  it("shows rate center dropdown after selecting a state", async () => {
    const user = userEvent.setup();
    renderNumberStep();

    await waitFor(() => {
      expect(screen.getByText("Colorado")).toBeInTheDocument();
    });

    await user.selectOptions(screen.getByLabelText("State"), "CO");

    await waitFor(() => {
      expect(screen.getByLabelText("City or area")).toBeInTheDocument();
    });
  });

  it("switches label to Province when Canada is selected", async () => {
    const user = userEvent.setup();
    renderNumberStep();

    await user.click(screen.getByRole("radio", { name: "Canada" }));

    expect(screen.getByLabelText("Province")).toBeInTheDocument();
  });

  it("lists available numbers once a rate center is selected", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    expect(await screen.findByText("(303) 555-1234")).toBeInTheDocument();
    expect(screen.getByText("(303) 555-5678")).toBeInTheDocument();
  });

  it("filters the number list by typed digits", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    await user.type(await screen.findByLabelText("Filter by number"), "1234");

    expect(screen.getByText("(303) 555-1234")).toBeInTheDocument();
    expect(screen.queryByText("(303) 555-5678")).not.toBeInTheDocument();
  });

  it("opens the detail view when a number is selected", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    await user.click(await screen.findByText("(303) 555-1234"));

    expect(
      screen.getByRole("button", { name: "Get this number" }),
    ).toBeInTheDocument();
    // The phone was named with its line: it is not asked for again.
    expect(
      screen.queryByLabelText("Phone name (optional)"),
    ).not.toBeInTheDocument();
  });

  it("returns to the grid via 'Choose a different number'", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    await user.click(await screen.findByText("(303) 555-1234"));
    await user.click(
      screen.getByRole("button", { name: "Choose a different number" }),
    );

    expect(screen.getByLabelText("Filter by number")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "Get this number" }),
    ).not.toBeInTheDocument();
  });

  it("purchases the selected number with the chosen billing type", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    await user.click(await screen.findByText("(303) 555-1234"));
    await user.click(screen.getByRole("radio", { name: /Flat rate/ }));
    await user.click(screen.getByRole("button", { name: "Get this number" }));

    await waitFor(() => expect(purchaseCall()).toBeDefined());
    const [, init] = purchaseCall()!;
    expect(JSON.parse(init.body)).toEqual({
      did: "3035551234",
      billing_type: "flat",
      friendly_name: "",
    });
  });

  it("asks for the name when the line step did not, and sends it", async () => {
    const user = userEvent.setup();
    renderNumberStep(true);
    await pickRateCenter(user);

    await user.click(await screen.findByText("(303) 555-1234"));
    await user.type(
      screen.getByLabelText("Phone name (optional)"),
      "Kitchen Rotary",
    );
    await user.click(screen.getByRole("radio", { name: /Flat rate/ }));
    await user.click(screen.getByRole("button", { name: "Get this number" }));

    await waitFor(() => expect(purchaseCall()).toBeDefined());
    const [, init] = purchaseCall()!;
    expect(init.method).toBe("POST");
    expect(JSON.parse(init.body)).toEqual({
      did: "3035551234",
      billing_type: "flat",
      friendly_name: "Kitchen Rotary",
    });
  });

  it("surfaces a purchase error", async () => {
    const user = userEvent.setup();
    renderNumberStep();
    await pickRateCenter(user);

    await user.click(await screen.findByText("(303) 555-1234"));

    // Fail only the purchase request, routed by URL so an unrelated background
    // refetch can't accidentally consume a one-shot mock.
    const fetchMock = fetch as unknown as ReturnType<typeof vi.fn>;
    fetchMock.mockImplementation((url: string) => {
      if (String(url).includes("purchase-number")) {
        return Promise.resolve({
          ok: false,
          status: 400,
          json: () => Promise.resolve({ detail: "Number no longer available" }),
        });
      }
      return Promise.resolve({
        ok: true,
        json: () => Promise.resolve(mockNumbers),
      });
    });

    await user.click(screen.getByRole("button", { name: "Get this number" }));

    expect(
      await screen.findByText("Number no longer available"),
    ).toBeInTheDocument();
  });

  describe("while the phone company is slow", () => {
    const WAITING = { step_data: { pending_did_order: { did: "3035551234" } } };
    type Answer = { status?: number; body: unknown } | Promise<never>;

    /** Answers by URL; anything not listed is answered as usual. */
    function answer(routes: Record<string, () => Answer>) {
      const usual = fetch as unknown as (url: string) => Promise<unknown>;
      const mock = vi.fn().mockImplementation(async (url: string) => {
        const key = Object.keys(routes).find((k) => String(url).includes(k));
        if (!key) return usual(url);
        const { status = 200, body } = await routes[key]();
        return { ok: status < 400, status, json: () => Promise.resolve(body) };
      });
      vi.stubGlobal("fetch", mock);
      return (part: string) =>
        mock.mock.calls.filter((c) => String(c[0]).includes(part)).length;
    }
    const managed = {
      initialArea: { location: "CO", city: "Denver" },
      fixedBillingType: "per_minute",
    } as const;
    const never = () => new Promise<never>(() => {});

    it("shows that it is finding the area, then the numbers", async () => {
      answer({ "rate-centers": never });
      renderNumberStep(false, managed);
      expect(await screen.findByRole("status")).toHaveTextContent(
        "Finding numbers near Denver…",
      );
    });

    it("shows that it is finding numbers, and says when it is slow", async () => {
      vi.useFakeTimers({ shouldAdvanceTime: true });
      try {
        const calls = answer({ "available-numbers": never });
        const { container } = renderNumberStep(false, managed);
        // The area is found first, under the same words.
        await waitFor(() => expect(calls("available-numbers")).toBe(1));
        expect(screen.getByText("Finding numbers near Denver…")).toBeVisible();
        expect(container.querySelector(".animate-spin")).not.toBeNull();
        expect(screen.queryByText(/slow to answer/)).toBeNull();
        await act(() => vi.advanceTimersByTimeAsync(SLOW_AFTER_MS));
        expect(screen.getByText(/slow to answer/)).toBeVisible();
      } finally {
        vi.useRealTimers();
      }
    });

    it("offers no other number while one is being confirmed", async () => {
      const calls = answer({
        "wizard/status": () => ({ body: WAITING }),
        "confirm-number-order": () => ({ body: { state: "confirming" } }),
      });
      renderNumberStep(false, managed);
      expect(
        await screen.findByRole("heading", { name: "Confirming your number" }),
      ).toBeInTheDocument();
      expect(screen.getByText(/\(303\) 555-1234/)).toBeInTheDocument();
      expect(screen.queryByText("(303) 555-5678")).toBeNull();
      await waitFor(() => expect(calls("confirm-number-order")).toBe(1));
    });

    it("turns to confirming when a purchase gets no answer", async () => {
      const user = userEvent.setup();
      let ordered = false;
      const calls = answer({
        "wizard/status": () => ({ body: ordered ? WAITING : {} }),
        "confirm-number-order": () => ({ body: { state: "confirming" } }),
        "purchase-number": () => {
          ordered = true;
          return { status: 503, body: { detail: "Still confirming" } };
        },
      });
      renderNumberStep(false, managed);
      await user.click(await screen.findByText("(303) 555-1234"));
      await user.click(screen.getByRole("button", { name: "Get this number" }));
      expect(
        await screen.findByRole("heading", { name: "Confirming your number" }),
      ).toBeInTheDocument();
      expect(calls("purchase-number")).toBe(1);
    });

    it("reads the setup again once the number is bought", async () => {
      const calls = answer({
        "wizard/status": () => ({ body: WAITING }),
        "confirm-number-order": () => ({ body: { state: "bought" } }),
      });
      renderNumberStep(false, managed);
      await waitFor(() => expect(calls("wizard/status")).toBe(2));
    });

    it("offers numbers again when the order did not go through", async () => {
      let waiting = true;
      answer({
        "wizard/status": () => ({ body: waiting ? WAITING : {} }),
        "confirm-number-order": () => {
          waiting = false;
          return { body: { state: "none" } };
        },
      });
      renderNumberStep(false, managed);
      expect(
        await screen.findByText("That number didn't go through"),
      ).toBeInTheDocument();
      expect(await screen.findByText("(303) 555-5678")).toBeInTheDocument();
    });

    it("asks to keep the page open while buying", async () => {
      const user = userEvent.setup();
      answer({ "purchase-number": never });
      renderNumberStep(false, managed);
      await user.click(await screen.findByText("(303) 555-1234"));
      await user.click(screen.getByRole("button", { name: "Get this number" }));
      expect(await screen.findByRole("status")).toHaveTextContent(
        "Getting your number…",
      );
      expect(
        screen.queryByRole("button", { name: "Choose a different number" }),
      ).toBeNull();
    });
  });
});
