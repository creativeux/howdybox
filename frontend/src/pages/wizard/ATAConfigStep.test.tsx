import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { ATAConfigResponse, WizardStatus } from "../../types/wizard";
import type { EditionResponse } from "../../api/generated/models";
import { TestEditionProvider } from "../../test/edition";
import { ATAConfigStep } from "./ATAConfigStep";

const baseStatus: WizardStatus = {
  session_id: "abc-123",
  path: "full",
  current_step: "ata_config",
  phone_id: null,
  step_data: {},
  account_connected: false,
  account_username: null,
  existing_phones: [],
};

const mockConfig: ATAConfigResponse = {
  primary_sip_server: "denver.voip.ms",
  sip_user_id: "100000_sub",
  authenticate_id: "100000_sub",
  authenticate_password: "s3cr3t-pass",
  nat_traversal: "STUN",
  stun_server: "stun.voip.ms",
  use_random_sip_port: false,
  use_random_rtp_port: true,
};

function renderATAConfigStep(edition: Partial<EditionResponse> = {}) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider edition={edition}>
        <MemoryRouter>
          <ATAConfigStep />
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

function mockFetch(impl: (url: string) => unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockImplementation((url: string) => {
      const result = impl(url) as {
        ok?: boolean;
        status?: number;
        data?: unknown;
      };
      return Promise.resolve({
        ok: result.ok ?? true,
        status: result.status ?? 200,
        json: () => Promise.resolve(result.data ?? {}),
      });
    }),
  );
}

describe("ATAConfigStep", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("asks for no settings where the deployment manages them", async () => {
    const urls: string[] = [];
    mockFetch((url) => {
      urls.push(url);
      return { data: baseStatus };
    });
    renderATAConfigStep({ line_credentials_managed: true });
    expect(screen.getByText("Plug in your adapter")).toBeInTheDocument();

    await userEvent.click(
      screen.getByRole("button", { name: "It's plugged in" }),
    );
    await waitFor(() =>
      expect(urls.some((u) => u.includes("ata-complete"))).toBe(true),
    );
    expect(urls.some((u) => u.includes("ata-config"))).toBe(false);
    expect(screen.queryByText("Authenticate Password")).not.toBeInTheDocument();
  });

  it("shows an error message when the config fails to load", async () => {
    mockFetch(() => ({ ok: false, status: 500, data: { detail: "boom" } }));
    renderATAConfigStep();

    await waitFor(() => {
      expect(
        screen.getByText(/We couldn't load the adapter settings/),
      ).toBeInTheDocument();
    });
  });

  describe("with a loaded config", () => {
    beforeEach(() => {
      mockFetch((url) => {
        if (url.includes("ata-config")) {
          return { data: mockConfig };
        }
        return { data: baseStatus };
      });
    });

    it("renders the configuration heading and instructions", async () => {
      renderATAConfigStep();
      await waitFor(() => {
        expect(screen.getByText("Adapter settings")).toBeInTheDocument();
      });
      expect(screen.getByText("How to enter them")).toBeInTheDocument();
    });

    it("renders the config setting labels and values", async () => {
      renderATAConfigStep();
      await waitFor(() => {
        expect(screen.getByText("Primary SIP Server")).toBeInTheDocument();
      });
      expect(screen.getByText("denver.voip.ms")).toBeInTheDocument();
      expect(screen.getByText("s3cr3t-pass")).toBeInTheDocument();
    });

    it("renders boolean settings as Yes/No", async () => {
      renderATAConfigStep();
      await waitFor(() => {
        expect(screen.getByText("Use Random SIP Port")).toBeInTheDocument();
      });
      // SIP port = false => "No", RTP port = true => "Yes"
      expect(screen.getByText("No")).toBeInTheDocument();
      expect(screen.getByText("Yes")).toBeInTheDocument();
    });

    it("renders the Copy All button and per-row Copy buttons", async () => {
      renderATAConfigStep();
      await waitFor(() => {
        expect(
          screen.getByRole("button", { name: "Copy all settings" }),
        ).toBeInTheDocument();
      });
      // One Copy button per setting row (8 settings).
      expect(
        screen.getAllByRole("button", { name: /^Copy (?!all)/ }),
      ).toHaveLength(8);
    });

    it("copies every setting, labelled, with Copy all", async () => {
      const user = userEvent.setup();
      renderATAConfigStep();

      await user.click(
        await screen.findByRole("button", { name: "Copy all settings" }),
      );

      const copied = await navigator.clipboard.readText();
      expect(copied.split("\n")).toHaveLength(8);
      expect(copied).toContain("Primary SIP Server: denver.voip.ms");
      expect(copied).toContain("Authenticate Password: s3cr3t-pass");
      expect(await screen.findByText("Copied")).toBeInTheDocument();
    });

    it("copies one setting from its row", async () => {
      const user = userEvent.setup();
      renderATAConfigStep();

      await user.click(
        await screen.findByRole("button", {
          name: "Copy Authenticate Password",
        }),
      );

      expect(await navigator.clipboard.readText()).toBe("s3cr3t-pass");
    });

    it("renders the complete button", async () => {
      renderATAConfigStep();
      await waitFor(() => {
        expect(
          screen.getByRole("button", { name: "I've entered the settings" }),
        ).toBeInTheDocument();
      });
    });

    it("posts to the ata-complete endpoint when the complete button is clicked", async () => {
      const user = userEvent.setup();
      const fetchMock = vi.mocked(fetch);
      renderATAConfigStep();

      await waitFor(() => {
        expect(
          screen.getByRole("button", { name: "I've entered the settings" }),
        ).toBeInTheDocument();
      });

      await user.click(
        screen.getByRole("button", { name: "I've entered the settings" }),
      );

      await waitFor(() => {
        expect(fetchMock).toHaveBeenCalledWith(
          expect.stringContaining("/api/v1/wizard/ata-complete"),
          expect.objectContaining({ method: "POST" }),
        );
      });
    });
  });
});
