import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactNode } from "react";
import { MemoryRouter } from "react-router-dom";
import { vi } from "vitest";
import type { EditionResponse } from "../api/generated/models";
import {
  AuthContext,
  type AuthContextValue,
} from "../contexts/auth-context-value";
import {
  PhoneContext,
  type PhoneContextValue,
} from "../contexts/phone-context-value";
import { testAuth } from "./auth";
import { TestEditionProvider } from "./edition";

export const TEST_PHONE = { did: "3035550142", description: "Kitchen rotary" };

export interface RenderAppOptions {
  path?: string;
  auth?: Partial<AuthContextValue>;
  phones?: PhoneContextValue["dids"];
  edition?: Partial<EditionResponse>;
}

/**
 * Render a screen inside everything a signed-in screen expects: query
 * client, edition, router, auth and the phone selection.
 */
export function renderApp(
  ui: ReactNode,
  { path = "/", auth, phones = [TEST_PHONE], edition }: RenderAppOptions = {},
) {
  const queryClient = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={queryClient}>
      <TestEditionProvider edition={edition}>
        <MemoryRouter initialEntries={[path]}>
          <AuthContext.Provider value={testAuth(auth)}>
            <PhoneContext.Provider
              value={{
                dids: phones,
                isLoading: false,
                selectedDid: phones[0]?.did,
                setSelectedDid: vi.fn(),
              }}
            >
              {ui}
            </PhoneContext.Provider>
          </AuthContext.Provider>
        </MemoryRouter>
      </TestEditionProvider>
    </QueryClientProvider>,
  );
}

type Reply = unknown | { status: number };

/**
 * Stub `fetch` by URL. Each key is matched as a substring of the request
 * URL (first match wins); a value of `{ status }` answers with that error
 * status. URLs with no match answer 404.
 */
export function stubApi(routes: Record<string, Reply>) {
  const fetchMock = vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    const key = Object.keys(routes).find((k) => url.includes(k));
    const reply = key === undefined ? { status: 404 } : routes[key];
    const isError =
      typeof reply === "object" &&
      reply !== null &&
      "status" in reply &&
      Object.keys(reply).length === 1;
    const status = isError ? (reply as { status: number }).status : 200;
    return Promise.resolve({
      ok: status < 400,
      status,
      json: () => Promise.resolve(isError ? { detail: "error" } : reply),
      text: () => Promise.resolve(""),
    } as Response);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}
