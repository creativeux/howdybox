// Mailpit's HTTP API (https://mailpit.axllent.org/docs/api-v1/): the
// confirmation email the app sent, read the way a person would read it.

const MAILPIT = process.env.MAILPIT_URL ?? "http://127.0.0.1:8025";

interface Summary {
  ID: string;
}

interface Search {
  messages: Summary[];
}

interface Message {
  Text: string;
}

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(`${MAILPIT}${path}`);
  if (!response.ok) {
    throw new Error(`Mailpit ${path}: HTTP ${response.status}`);
  }
  return (await response.json()) as T;
}

/** The text of the newest email to `address`, waiting up to `timeoutMs`. */
export async function latestEmailTo(
  address: string,
  timeoutMs = 20_000,
): Promise<string> {
  const query = encodeURIComponent(`to:"${address}"`);
  const deadline = Date.now() + timeoutMs;
  for (;;) {
    let lastError = "";
    try {
      const found = await getJson<Search>(`/api/v1/search?query=${query}`);
      const newest = found.messages[0];
      if (newest) {
        return (await getJson<Message>(`/api/v1/message/${newest.ID}`)).Text;
      }
    } catch (error) {
      // Mailpit not answering yet: keep trying until the deadline.
      lastError = ` (last error: ${String(error)})`;
    }
    if (Date.now() > deadline) {
      throw new Error(
        `no email to ${address} within ${timeoutMs} ms${lastError}`,
      );
    }
    await new Promise((resolve) => setTimeout(resolve, 500));
  }
}

/** The first link in `text` to `path`, without its origin (the token is in
 * the fragment). The link's host is the app's FRONTEND_URL, which need not
 * be the address the test reaches the app at, so only the rest is kept. */
export function linkPath(text: string, path: string): string {
  const match = text.match(/https?:\/\/\S+/g)?.find((url) => {
    return URL.canParse(url) && new URL(url).pathname === path;
  });
  if (!match) {
    throw new Error(`no ${path} link in the email`);
  }
  const url = new URL(match);
  return `${url.pathname}${url.search}${url.hash}`;
}
