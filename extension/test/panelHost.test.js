import { describe, it, expect, vi } from "vitest";
import { createPanelHost } from "../src/lib/panelHost.js";

const PATH = "src/panel.html";
const tick = () => new Promise((r) => setTimeout(r, 0));

function chromeEnv({ openRejects = false } = {}) {
  return {
    sidePanel: {
      setPanelBehavior: vi.fn(() => Promise.resolve()),
      setOptions: vi.fn(() => Promise.resolve()),
      open: vi.fn(() => (openRejects ? Promise.reject(new Error("no gesture")) : Promise.resolve())),
    },
    action: { onClicked: { addListener: vi.fn() } },
    path: PATH,
  };
}

function firefoxEnv() {
  return {
    sidebarAction: { toggle: vi.fn(() => Promise.resolve()), open: vi.fn(() => Promise.resolve()) },
    action: { onClicked: { addListener: vi.fn() } },
    path: PATH,
  };
}

describe("createPanelHost (Chrome side panel)", () => {
  it("setup turns off open-on-click, sets the panel path and registers one listener", () => {
    const env = chromeEnv();
    createPanelHost(env).setup();
    expect(env.sidePanel.setPanelBehavior).toHaveBeenCalledWith({ openPanelOnActionClick: false });
    expect(env.sidePanel.setOptions).toHaveBeenCalledWith({ path: PATH, enabled: true });
    expect(env.action.onClicked.addListener).toHaveBeenCalledTimes(1);
  });
  it("chromeOpensThenReports: open first with the tab's window, then onAction", () => {
    const env = chromeEnv();
    const order = [];
    env.sidePanel.open.mockImplementation(() => {
      order.push("open");
      return Promise.resolve();
    });
    const onAction = vi.fn(() => order.push("onAction"));
    createPanelHost({ ...env, onAction }).setup();
    const tab = { id: 5, windowId: 9 };
    env.action.onClicked.addListener.mock.calls[0][0](tab);
    expect(env.sidePanel.open).toHaveBeenCalledWith({ windowId: 9 });
    expect(onAction).toHaveBeenCalledWith(tab);
    expect(order).toEqual(["open", "onAction"]);
  });
  it("listenerRegisteredOnce: setup twice, one press, one open and one onAction", () => {
    const env = chromeEnv();
    const onAction = vi.fn();
    const host = createPanelHost({ ...env, onAction });
    host.setup();
    host.setup();
    expect(env.action.onClicked.addListener).toHaveBeenCalledTimes(1);
    env.action.onClicked.addListener.mock.calls[0][0]({ windowId: 1 });
    expect(env.sidePanel.open).toHaveBeenCalledTimes(1);
    expect(onAction).toHaveBeenCalledTimes(1);
  });
  it("a press without onAction passes and a throwing open does not escape", () => {
    const env = chromeEnv();
    env.sidePanel.open = vi.fn(() => {
      throw new Error("boom");
    });
    createPanelHost(env).setup();
    expect(() => env.action.onClicked.addListener.mock.calls[0][0]({ windowId: 1 })).not.toThrow();
  });
  it("openFromGesture opens the window's side panel", () => {
    const env = chromeEnv();
    createPanelHost(env).openFromGesture(4);
    expect(env.sidePanel.open).toHaveBeenCalledWith({ windowId: 4 });
  });
  it("open targets the window and swallows a rejection", async () => {
    const env = chromeEnv({ openRejects: true });
    const unhandled = vi.fn();
    process.on("unhandledRejection", unhandled);
    createPanelHost(env).open(7);
    await tick();
    process.off("unhandledRejection", unhandled);
    expect(env.sidePanel.open).toHaveBeenCalledWith({ windowId: 7 });
    expect(unhandled).not.toHaveBeenCalled();
  });
});

describe("createPanelHost (Firefox sidebar)", () => {
  it("firefoxOpensNotToggles: setup twice, one press opens once, reports, never toggles", () => {
    const env = firefoxEnv();
    const onAction = vi.fn();
    const host = createPanelHost({ ...env, onAction });
    host.setup();
    host.setup();
    expect(env.action.onClicked.addListener).toHaveBeenCalledTimes(1);
    const tab = { id: 2 };
    env.action.onClicked.addListener.mock.calls[0][0](tab);
    expect(env.sidebarAction.open).toHaveBeenCalledTimes(1);
    expect(env.sidebarAction.toggle).not.toHaveBeenCalled();
    expect(onAction).toHaveBeenCalledWith(tab);
  });
  it("the listener opens synchronously, before onAction, before returning", () => {
    const env = firefoxEnv();
    const order = [];
    env.sidebarAction.open = vi.fn(() => {
      order.push("open");
      return Promise.resolve();
    });
    createPanelHost({ ...env, onAction: () => order.push("onAction") }).setup();
    const ret = env.action.onClicked.addListener.mock.calls[0][0]({});
    expect(order).toEqual(["open", "onAction"]);
    expect(ret instanceof Promise).toBe(false);
  });
  it("openFromGesture opens the sidebar", () => {
    const env = firefoxEnv();
    createPanelHost(env).openFromGesture(3);
    expect(env.sidebarAction.open).toHaveBeenCalledTimes(1);
  });
  it("open is a no-op and never throws", () => {
    const env = firefoxEnv();
    expect(() => createPanelHost(env).open(3)).not.toThrow();
    expect(env.sidebarAction.open).not.toHaveBeenCalled();
    expect(env.sidebarAction.toggle).not.toHaveBeenCalled();
  });
  it("a synchronously throwing open does not escape the listener", () => {
    const env = firefoxEnv();
    env.sidebarAction.open = vi.fn(() => {
      throw new Error("boom");
    });
    createPanelHost(env).setup();
    expect(() => env.action.onClicked.addListener.mock.calls[0][0]()).not.toThrow();
  });
});

describe("createPanelHost (neither API)", () => {
  it("setup and open are no-ops", () => {
    const host = createPanelHost({ path: PATH });
    expect(() => {
      host.setup();
      host.open(1);
      host.openFromGesture(1);
    }).not.toThrow();
  });
});
