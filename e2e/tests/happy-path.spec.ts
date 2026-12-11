import { expect, test, type Page } from "@playwright/test";

import { latestEmailTo, linkPath } from "./mailpit";

// The whole first-run journey in a browser, against the VoIP.ms mock
// (scenario fresh-account): sign up, confirm the email, walk the setup
// wizard on the full path, and land on a ready Home.

const MOCK = process.env.E2E_MOCK_URL ?? "http://localhost:8100";

async function continueWith(page: Page, name: string | RegExp): Promise<void> {
  await page.getByRole("button", { name }).click();
}

/** Get the first number for sale that the app takes. The mock is reset
 * for each run but the app's database is not, and the app keeps one owner
 * per number: a number an earlier local run bought is refused, so the next
 * one is tried. (CI starts from an empty database.) */
async function getAFreeNumber(page: Page): Promise<void> {
  // The scenario's numbers are all 555-01xx (reserved for fiction).
  const rows = page.getByRole("button", { name: /555.?01\d\d/ });
  await expect(rows.first()).toBeVisible();
  const count = await rows.count();
  for (let i = 0; i < count; i++) {
    await rows.nth(i).click();
    await page.getByRole("radio", { name: /^Per minute/ }).check();
    // Decide from the app's answer, not the screen: an earlier attempt's
    // notice stays up while this one is in flight.
    const [answer] = await Promise.all([
      page.waitForResponse((r) => r.url().endsWith("/wizard/purchase-number")),
      continueWith(page, "Get this number"),
    ]);
    if (answer.ok()) {
      await expect(
        page.getByRole("heading", {
          name: "Enter these settings in your adapter",
        }),
      ).toBeVisible();
      return;
    }
    expect(answer.status(), "only a taken number is tried again").toBe(409);
    await continueWith(page, "Choose a different number");
  }
  throw new Error(
    "every number for sale is taken in this database: start from a fresh " +
      "stack (docker compose -f docker-compose.yml " +
      "-f docker-compose.mock.yml down -v, then up)",
  );
}

test.beforeEach(async ({ request }) => {
  // A known starting state: fresh-account, no faults, an empty call log.
  const loaded = await request.post(`${MOCK}/_mock/scenario/fresh-account`);
  expect(loaded.ok()).toBe(true);
});

test("a new family sets up a phone from scratch", async ({ page }) => {
  const email = `e2e-${Date.now()}@example.com`;
  const password = `e2e-${crypto.randomUUID()}`;

  await test.step("sign up", async () => {
    await page.goto("/register");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password", { exact: true }).fill(password);
    await page.getByLabel("Confirm password").fill(password);
    await continueWith(page, "Create account");
    await expect(
      page.getByRole("heading", { name: "Let's set up your phone" }),
    ).toBeVisible();
  });

  await test.step("confirm the email", async () => {
    const text = await latestEmailTo(email);
    await page.goto(linkPath(text, "/confirm-email"));
    await expect(page.getByText("Your email is confirmed")).toBeVisible();
    await page.getByRole("link", { name: "Go to HowdyBox" }).click();
    await page.getByRole("link", { name: "Start setup" }).click();
  });

  await test.step("welcome: starting from scratch", async () => {
    await page.getByText("Starting from scratch").click();
    await continueWith(page, "Begin setup");
  });

  await test.step("connect the account", async () => {
    await page.getByLabel("VoIP.ms email").fill("dev@example.com");
    await page.getByLabel("API password").fill("mock-api-password");
    await continueWith(page, "Connect account");
    await expect(
      page.getByRole("heading", { name: "Connect the adapter and the phone" }),
    ).toBeVisible();
  });

  await test.step("hardware guide", async () => {
    await continueWith(page, "I've completed this");
  });

  await test.step("create the line", async () => {
    await page.getByLabel("Phone name (optional)").fill("Kitchen phone");
    await continueWith(page, "Create phone line");
    await expect(
      page.getByRole("heading", { name: "Choose a phone number" }),
    ).toBeVisible();
  });

  await test.step("choose a number", async () => {
    await page.getByLabel("State").selectOption({ label: "Colorado" });
    await page.getByLabel("City or area").selectOption({ index: 1 });
    await getAFreeNumber(page);
  });

  await test.step("adapter settings", async () => {
    await continueWith(page, "I've entered the settings");
  });

  await test.step("911 address", async () => {
    await page.getByLabel("First name").fill("Example");
    await page.getByLabel("Last name").fill("Family");
    await page.getByLabel("Email").fill("family@example.com");
    await page.getByLabel("Street number").fill("100");
    await page.getByLabel("Street name").fill("Example Street");
    await page.getByLabel("City").fill("Denver");
    await page.getByLabel("State").fill("CO");
    await page.getByLabel("ZIP").fill("80202");
    await continueWith(page, "Save address");
    await expect(
      page.getByRole("heading", { name: "Test the phone" }),
    ).toBeVisible();
  });

  await test.step("test call", async () => {
    // fresh-account registers a new line a few seconds after it is made.
    await expect(page.getByText("Your phone is connected")).toBeVisible({
      timeout: 30_000,
    });
    // A dial tone, a call out, a call in: each question appears once the
    // one before it is answered.
    for (const check of ["Check 1", "Check 2", "Check 3"]) {
      await page
        .getByRole("group", { name: check })
        .getByRole("button", { name: "Yes" })
        .click();
    }
    await continueWith(page, "Finish setup");
  });

  await test.step("complete, then Home", async () => {
    await expect(
      page.getByRole("heading", { name: "Your phone is ready" }),
    ).toBeVisible();
    await expect(page.getByText("Kitchen phone")).toBeVisible();
    await page.getByRole("link", { name: "Go to Home" }).click();
    // Home is the phone's own page now, not "Let's set up your phone".
    await expect(
      page.getByRole("heading", { level: 1, name: "Kitchen phone" }),
    ).toBeVisible();
    await expect(page.getByText("No calls yet.")).toBeVisible();
    await expect(page.getByText("Who can call")).toBeVisible();
  });
});
