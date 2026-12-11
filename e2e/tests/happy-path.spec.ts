import {
  expect,
  test,
  type APIRequestContext,
  type Locator,
  type Page,
} from "@playwright/test";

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
async function getAFreeNumber(page: Page): Promise<string> {
  // The scenario's numbers are all 555-01xx (reserved for fiction).
  const rows = page.getByRole("button", { name: /555.?01\d\d/ });
  await expect(rows.first()).toBeVisible();
  const count = await rows.count();
  for (let i = 0; i < count; i++) {
    const shown = (await rows.nth(i).textContent())?.match(
      /\(\d{3}\) \d{3}-\d{4}/,
    )?.[0];
    expect(shown, "each row shows its number").toBeTruthy();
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
      return shown as string;
    }
    // Only "already taken" is tried again; any other refusal is a failure.
    expect(answer.status()).toBe(409);
    expect(JSON.stringify(await answer.json())).toContain(
      "That number is no longer available",
    );
    await continueWith(page, "Choose a different number");
  }
  throw new Error(
    "every number for sale is taken in this database: start from a fresh " +
      "stack (docker compose -f docker-compose.yml " +
      "-f docker-compose.mock.yml down -v, then up)",
  );
}

// The hardware guide's five parts, each with a phrase from its text.
const HARDWARE_GUIDE = [
  { title: "Equipment overview", says: "Grandstream HT801 adapter" },
  { title: "Network setup", says: "INTERNET port" },
  { title: "Phone connection", says: "HT801 (PHONE port)" },
  { title: "Wiring guide (rotary phones)", says: "Yellow wire: ringer" },
  { title: "Power on", says: "POWER LED to be solid green" },
];

/** One adapter setting's value, in the row with its own copy button. */
function settingValue(page: Page, label: string): Locator {
  return page
    .locator(".fa-kv", {
      has: page.getByRole("button", { name: `Copy ${label}`, exact: true }),
    })
    .locator(".hb-mono");
}

/** The line the wizard made, as the mock holds it. */
async function theOnlyLine(request: APIRequestContext): Promise<string> {
  const state = await request.get(`${MOCK}/_mock/state`);
  expect(state.ok()).toBe(true);
  const lines = (
    (await state.json()) as { sub_accounts: { account: string }[] }
  ).sub_accounts;
  expect(lines).toHaveLength(1);
  return lines[0].account;
}

// "Copy all" writes to the clipboard; the test reads it back.
test.use({ permissions: ["clipboard-read", "clipboard-write"] });

test.beforeEach(async ({ request }) => {
  // A known starting state: fresh-account, no faults, an empty call log.
  const loaded = await request.post(`${MOCK}/_mock/scenario/fresh-account`);
  expect(loaded.ok()).toBe(true);
});

test("a new family sets up a phone from scratch", async ({ page, request }) => {
  const email = `e2e-${Date.now()}@example.com`;
  const password = `e2e-${crypto.randomUUID()}`;
  let bought = "";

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
    const scratch = page.getByRole("radio", { name: /Starting from scratch/ });
    await scratch.check();
    await expect(scratch).toBeChecked();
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

  await test.step("hardware guide: all five parts", async () => {
    // Each part opens on its own (opening one closes the last); read them
    // in order, as the page asks, before saying it is done.
    for (const [i, part] of HARDWARE_GUIDE.entries()) {
      const toggle = page.getByRole("button", {
        name: `${i + 1}. ${part.title}`,
      });
      if ((await toggle.getAttribute("aria-expanded")) !== "true") {
        await toggle.click();
      }
      await expect(toggle).toHaveAttribute("aria-expanded", "true");
      const panel = page.locator(
        `#${await toggle.getAttribute("aria-controls")}`,
      );
      await expect(panel).toContainText(part.says);
    }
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
    bought = await getAFreeNumber(page);
  });

  await test.step("adapter settings: the line just made", async () => {
    // The settings name the line the wizard created at the mock.
    const line = await theOnlyLine(request);
    const expected: Record<string, string | RegExp> = {
      "Primary SIP Server": /\.voip\.ms$/,
      "SIP User ID": line,
      "Authenticate ID": line,
      "Authenticate Password": /^\S{8,}$/,
      "NAT Traversal": "Keep-Alive",
      "STUN Server": "stun.voip.ms",
      "Use Random SIP Port": "Yes",
      "Use Random RTP Port": "Yes",
    };
    for (const [label, value] of Object.entries(expected)) {
      const shown = settingValue(page, label);
      await shown.scrollIntoViewIfNeeded();
      await expect(shown).toHaveText(value);
    }

    // Copy all, as someone would before opening the adapter's own page.
    // The clipboard is the proof; the button's "Copied" lasts 2 s only.
    await page.getByRole("button", { name: "Copy all settings" }).click();
    await expect
      .poll(() => page.evaluate(() => navigator.clipboard.readText()))
      .toContain(`SIP User ID: ${line}`);
    const copied = await page.evaluate(() => navigator.clipboard.readText());
    expect(copied).toContain(`SIP User ID: ${line}`);
    expect(copied).toContain("STUN Server: stun.voip.ms");

    // The six instructions for entering them in the HT801.
    const instructions = page
      .getByRole("list")
      .filter({ hasText: "FXS Port" })
      .getByRole("listitem");
    await expect(instructions).toHaveCount(6);
    await instructions.last().scrollIntoViewIfNeeded();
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
    // The number the app set up is the one bought.
    await expect(
      page.locator(".fa-kv", { hasText: "Phone number" }),
    ).toContainText(bought);
    await page.getByRole("link", { name: "Go to Home" }).click();
    // Home is the phone's own page now, not "Let's set up your phone".
    await expect(
      page.getByRole("heading", { level: 1, name: "Kitchen phone" }),
    ).toBeVisible();
    // The phone's status, worked out from the line, the routing and the
    // rules: not "isn't connected" or "calls aren't getting through".
    await expect(page.getByText("Your phone is ready to use.")).toBeVisible();
    await expect(page.getByText("No calls yet.")).toBeVisible();
    // The rules loaded (the row says "Checking…" until they do).
    const rules = page.getByRole("link", { name: /Who can call/ });
    await expect(rules).toBeVisible();
    await expect(rules).not.toContainText("Checking");
  });
});
