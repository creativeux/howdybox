import { act, fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { SaveNote } from "./SaveNote";
import { useLatestWrite, useSavedSetting } from "./useSavedSetting";

type Options = { onSuccess: () => void; onError: () => void };

/** A save that settles only when the test says so, like a real request. */
function server() {
  const requests: { value: boolean; options: Options }[] = [];
  const save = vi.fn((value: boolean, options: Options) => {
    requests.push({ value, options });
  });
  return {
    save,
    requests,
    succeed: (index: number) => act(() => requests[index].options.onSuccess()),
    fail: (index: number) => act(() => requests[index].options.onError()),
  };
}

function Setting({
  saved,
  save,
}: {
  saved: boolean;
  save: (value: boolean, options: Options) => void;
}) {
  const setting = useSavedSetting(saved, save);
  return (
    <>
      <button
        type="button"
        role="switch"
        aria-checked={setting.value}
        onClick={() => setting.change(!setting.value)}
      >
        Let other callers through
      </button>
      <SaveNote state={setting.state} error="We couldn't save that." />
    </>
  );
}

const toggle = () => screen.getByRole("switch");
const isOn = () => toggle().getAttribute("aria-checked") === "true";

afterEach(() => {
  vi.useRealTimers();
});

describe("a setting that saves as it changes", () => {
  it("shows the choice at once and says Saved only when the save succeeds", async () => {
    const api = server();
    render(<Setting saved={false} save={api.save} />);

    await userEvent.click(toggle());
    expect(isOn()).toBe(true);
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();

    api.succeed(0);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
    expect(isOn()).toBe(true);
  });

  it("follows the server again after a save, so the other parent's change shows", async () => {
    const api = server();
    const { rerender } = render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle());
    api.succeed(0);

    // The refetch after the save brings back what was saved.
    rerender(<Setting saved={true} save={api.save} />);
    expect(isOn()).toBe(true);

    // Later the other parent turns it off, and a refetch brings that in.
    rerender(<Setting saved={false} save={api.save} />);
    expect(isOn()).toBe(false);
  });

  it("does not flicker back while the refetch after a save is still on its way", async () => {
    const api = server();
    const { rerender } = render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle());
    api.succeed(0);
    // Rendered again before the server value has changed.
    rerender(<Setting saved={false} save={api.save} />);
    expect(isOn()).toBe(true);
  });

  it("sends one request at a time, and the last choice wins", async () => {
    const api = server();
    render(<Setting saved={false} save={api.save} />);

    await userEvent.click(toggle()); // on
    await userEvent.click(toggle()); // off
    await userEvent.click(toggle()); // on
    // Only the first has been sent; the rest wait for it.
    expect(api.save).toHaveBeenCalledTimes(1);
    expect(isOn()).toBe(true);

    await userEvent.click(toggle()); // off: the last choice
    api.succeed(0);
    // The server holds "on" and the screen shows "off": not saved yet.
    expect(screen.queryByText("Saved.")).not.toBeInTheDocument();
    expect(api.save).toHaveBeenCalledTimes(2);
    expect(api.requests[1].value).toBe(false);

    api.succeed(1);
    expect(isOn()).toBe(false);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
    expect(api.save).toHaveBeenCalledTimes(2);
  });

  it("does not send again when the waiting choice is what was just saved", async () => {
    const api = server();
    render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle()); // on, sent
    await userEvent.click(toggle()); // off, waiting
    await userEvent.click(toggle()); // on again, replaces what was waiting
    api.succeed(0);
    expect(api.save).toHaveBeenCalledTimes(1);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
    expect(isOn()).toBe(true);
  });

  it("goes back to the saved value when the latest choice fails", async () => {
    const api = server();
    render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle());
    api.fail(0);
    expect(isOn()).toBe(false);
    expect(screen.getByRole("alert")).toHaveTextContent(
      "We couldn't save that.",
    );
  });

  it("does not undo a newer choice when an older save fails", async () => {
    const api = server();
    render(<Setting saved={true} save={api.save} />);
    await userEvent.click(toggle()); // off, sent
    await userEvent.click(toggle()); // on, waiting
    api.fail(0);

    // The newer choice stands and is sent; no failure is reported for it.
    expect(isOn()).toBe(true);
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
    expect(api.requests[1].value).toBe(true);
    api.succeed(1);
    expect(screen.getByText("Saved.")).toBeInTheDocument();
  });

  it("sends a waiting choice after the screen is left, once the save on its way has finished", async () => {
    const api = server();
    const { unmount } = render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle()); // on, sent
    await userEvent.click(toggle()); // off, waiting
    unmount();
    // Never two requests for the same setting at once.
    expect(api.save).toHaveBeenCalledTimes(1);

    api.succeed(0);
    expect(api.save).toHaveBeenCalledTimes(2);
    expect(api.requests[1].value).toBe(false);
  });

  it("still sends the waiting choice after the screen is left when the save on its way fails", async () => {
    const api = server();
    const { unmount } = render(<Setting saved={false} save={api.save} />);
    await userEvent.click(toggle()); // on, sent
    await userEvent.click(toggle()); // off, waiting
    unmount();
    api.fail(0);
    expect(api.save).toHaveBeenCalledTimes(2);
    expect(api.requests[1].value).toBe(false);
  });
});

describe("a value held back for a moment (a slider)", () => {
  function Slider({
    save,
  }: {
    save: (value: number, options: Options) => void;
  }) {
    const { value, write } = useLatestWrite<number>(0, save);
    return (
      <>
        <output>{value}</output>
        <button type="button" onClick={() => write(value + 1, 600)}>
          Later
        </button>
        <button type="button" onClick={() => write(value + 1)}>
          Now
        </button>
      </>
    );
  }
  function sliderServer() {
    const requests: { value: number; options: Options }[] = [];
    const save = vi.fn((value: number, options: Options) => {
      requests.push({ value, options });
    });
    return { save, requests };
  }
  const press = (name: string) =>
    fireEvent.click(screen.getByRole("button", { name }));
  const wait = () => act(() => vi.advanceTimersByTime(600));

  it("waits for the save on its way when the screen is left with a change held back", () => {
    vi.useFakeTimers();
    const api = sliderServer();
    const { unmount } = render(<Slider save={api.save} />);
    press("Now"); // 1, sent
    press("Later"); // 2, held back
    unmount();
    expect(api.save).toHaveBeenCalledTimes(1);

    act(() => api.requests[0].options.onSuccess());
    expect(api.requests.map((r) => r.value)).toEqual([1, 2]);
    wait();
    expect(api.save).toHaveBeenCalledTimes(2);
  });

  it("sends a held-back change at once when the screen is left with nothing on its way", () => {
    vi.useFakeTimers();
    const api = sliderServer();
    const { unmount } = render(<Slider save={api.save} />);
    press("Later");
    unmount();
    expect(api.requests.map((r) => r.value)).toEqual([1]);
  });

  it("drops a waiting change that a newer one replaces, so the older is never sent after it", () => {
    vi.useFakeTimers();
    const api = sliderServer();
    render(<Slider save={api.save} />);
    press("Now"); // A = 1, sent
    press("Now"); // C = 2, waiting behind A
    press("Later"); // D = 3, held back: replaces C
    act(() => api.requests[0].options.onSuccess());
    // C is not sent ahead of D.
    expect(api.requests.map((r) => r.value)).toEqual([1]);
    wait();
    expect(api.requests.map((r) => r.value)).toEqual([1, 3]);
  });
});
