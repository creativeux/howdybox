import { afterEach, describe, expect, it } from "vitest";
import {
  loginPathFor,
  rememberReturnTo,
  safeReturnTo,
  takeReturnTo,
} from "./returnTo";

describe("safeReturnTo", () => {
  it.each([
    ["/calls", "/calls"],
    ["/calls?range=30d", "/calls?range=30d"],
    ["/settings/help/advanced", "/settings/help/advanced"],
  ])("keeps a page on this site: %s", (next, expected) => {
    expect(safeReturnTo(next)).toBe(expected);
  });

  it.each([
    null,
    undefined,
    "",
    "calls",
    "https://example.com/",
    "//example.com/",
    "/\\example.com/",
    "/login",
    "/login?next=/calls",
    "/register",
    "/auth/callback?code=x",
    "/forgot-password",
    "/reset-password#token=abc",
    "/reset-password?token=abc",
    "/confirm-email#token=abc",
    "/\t/example.com",
    "/\n/example.com",
    "/\r\\example.com",
    "/\t\\example.com",
    "/login\t",
    "/LOGIN/../login",
  ])("sends anything else Home: %s", (next) => {
    expect(safeReturnTo(next)).toBe("/");
  });
});

describe("loginPathFor", () => {
  it("names the page to come back to", () => {
    expect(loginPathFor("/controls?x=1")).toBe(
      "/login?next=%2Fcontrols%3Fx%3D1",
    );
  });

  it("leaves Home out", () => {
    expect(loginPathFor("/")).toBe("/login");
  });
});

describe("rememberReturnTo and takeReturnTo", () => {
  afterEach(() => sessionStorage.clear());

  it("gives the page back once", () => {
    rememberReturnTo("/calls");
    expect(takeReturnTo()).toBe("/calls");
    expect(takeReturnTo()).toBe("/");
  });

  it("does not keep a page off the site", () => {
    rememberReturnTo("//example.com/");
    expect(takeReturnTo()).toBe("/");
  });
});
