import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  apiFetch,
  clearSession,
  fmtAED,
  getToken,
  normalizeApiPath,
  setSession,
  triggerRbacDenied,
  unwrapList,
} from "../api";

describe("api client utilities", () => {
  beforeEach(() => {
    localStorage.clear();
    vi.restoreAllMocks();
  });

  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("normalizes legacy /api paths to /api/v1 while leaving /api/v1 intact", () => {
    expect(normalizeApiPath("/api/org/projects")).toBe("/api/v1/org/projects");
    expect(normalizeApiPath("/api/v1/stage12/boqs")).toBe("/api/v1/stage12/boqs");
  });

  it("unwraps both array and paginated envelope responses", () => {
    expect(unwrapList([{ id: 1 }])).toEqual([{ id: 1 }]);
    expect(unwrapList({ items: [{ id: 2 }], total: 5, limit: 1, offset: 0, has_more: true })).toEqual([{ id: 2 }]);
    expect(unwrapList(null)).toEqual([]);
  });

  it("formats AED currency values consistently", () => {
    expect(fmtAED(12500.5)).toBe("AED 12,500.50");
    expect(fmtAED(null)).toBe("AED 0.00");
  });

  it("attaches Idempotency-Key and Bearer token on POST mutations", async () => {
    setSession("tok-user-a", { user_id: 1, email: "a@abc.ae", full_name: "A", role: "ADMIN" });
    const fetchMock = vi.fn().mockResolvedValue(new Response(JSON.stringify({ ok: true }), { status: 200 }));
    vi.stubGlobal("fetch", fetchMock);

    await apiFetch("/api/stage12/boqs", { method: "POST", body: JSON.stringify({ title: "Test" }) });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(String(url)).toContain("/api/v1/stage12/boqs");
    const hdrs = init.headers as Record<string, string>;
    expect(hdrs.Authorization).toBe("Bearer tok-user-a");
    expect(hdrs["Idempotency-Key"]).toBeTruthy();
  });

  it("preserves newer replacement session if an older 401 finishes late", async () => {
    setSession("old-token", { user_id: 1, email: "a@abc.ae", full_name: "A", role: "ADMIN" });
    const expiredListener = vi.fn();
    window.addEventListener("abc-auth-expired", expiredListener);

    vi.stubGlobal("fetch", async () => {
      // Simulate user signing into newer account before old 401 response completes
      setSession("new-token", { user_id: 2, email: "b@abc.ae", full_name: "B", role: "FINANCE" });
      return new Response(JSON.stringify({ detail: "Expired" }), { status: 401 });
    });

    await expect(apiFetch("/api/v1/org/bootstrap")).rejects.toThrow("Expired");
    expect(getToken()).toBe("new-token");
    expect(expiredListener).not.toHaveBeenCalled();
    window.removeEventListener("abc-auth-expired", expiredListener);
    clearSession();
  });

  it("dispatches abc-rbac-denied with parsed authorized roles on 403", async () => {
    setSession("pm-token", { user_id: 3, email: "pm@abc.ae", full_name: "PM", role: "PROJECT_MANAGER" });
    let captured: CustomEvent | null = null;
    const listener = (ev: Event) => {
      captured = ev as CustomEvent;
    };
    window.addEventListener("abc-rbac-denied", listener);

    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            detail: "Due to role-based access, 'PROJECT_MANAGER' cannot perform this action. Authorized: FINANCE, ADMIN",
          }),
          { status: 403 }
        )
    );

    await expect(apiFetch("/api/v1/org/customers/1", { method: "PATCH", body: "{}" })).rejects.toThrow("role-based access");
    expect(captured).not.toBeNull();
    expect(captured!.detail.authorizedRoles).toBe("FINANCE, ADMIN");
    window.removeEventListener("abc-rbac-denied", listener);
  });

  it("allows direct triggerRbacDenied calls for locked UI controls", () => {
    let seenRole = "";
    const listener = (ev: Event) => {
      seenRole = (ev as CustomEvent).detail.authorizedRoles;
    };
    window.addEventListener("abc-rbac-denied", listener);
    triggerRbacDenied("Finance only", "FINANCE, ADMIN");
    expect(seenRole).toBe("FINANCE, ADMIN");
    window.removeEventListener("abc-rbac-denied", listener);
  });
});
