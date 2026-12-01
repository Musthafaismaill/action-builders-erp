const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8001";
export const API_V1_PREFIX = "/api/v1";

export interface PaginatedResponse<T = unknown> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
  has_more: boolean;
}

export type ApiRequestInit = RequestInit & {
  idempotencyKey?: string;
};

export function createIdempotencyKey(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `idem-${Date.now()}-${Math.random().toString(36).slice(2, 10)}`;
}

export function normalizeApiPath(path: string): string {
  if (path.startsWith("/api/v1/") || path === "/api/v1") return path;
  if (path.startsWith("/api/")) return `${API_V1_PREFIX}${path.slice("/api".length)}`;
  return path;
}

export function unwrapList<T>(res: T[] | PaginatedResponse<T> | null | undefined): T[] {
  if (!res) return [];
  if (Array.isArray(res)) return res;
  return Array.isArray(res.items) ? res.items : [];
}

export interface SessionUser {
  user_id: number;
  email: string;
  full_name: string;
  role: string;
  branch_id?: number | null;
}

export interface UploadedAttachment {
  attachment_id: number;
  original_filename: string;
  mime_type: string;
  size_bytes: number;
  url: string;
}

export interface RbacDeniedDetail {
  message: string;
  authorizedRoles?: string;
  reason?: string;
}

export function triggerRbacDenied(reason?: string, authorizedRoles?: string) {
  if (typeof window === "undefined") return;
  window.dispatchEvent(
    new CustomEvent<RbacDeniedDetail>("abc-rbac-denied", {
      detail: {
        message: "Due to role-based access, you can't do this. Contact the authorized account.",
        authorizedRoles,
        reason,
      },
    })
  );
}

export function getToken(): string | null {
  if (typeof window === "undefined") return null;
  return localStorage.getItem("abc_erp_token");
}

export function setSession(token: string, user: SessionUser) {
  localStorage.setItem("abc_erp_token", token);
  localStorage.setItem("abc_erp_user", JSON.stringify(user));
}

export function clearSession() {
  localStorage.removeItem("abc_erp_token");
  localStorage.removeItem("abc_erp_user");
}

export function getStoredUser(): SessionUser | null {
  if (typeof window === "undefined") return null;
  const raw = localStorage.getItem("abc_erp_user");
  if (!raw) return null;
  try {
    return JSON.parse(raw) as SessionUser;
  } catch {
    return null;
  }
}

function extractAuthorizedRoles(detailText: string): string | undefined {
  const match = detailText.match(/(?:Authorized|Required):\s*(.+)$/i);
  if (match) return match[1].replace(/\.$/, "").trim();
  if (/Estimator\/QS,\s*Finance,\s*or Admin/i.test(detailText)) return "ESTIMATOR_QS, FINANCE, ADMIN";
  if (/Finance or Admin/i.test(detailText) || /before Finance verifies/i.test(detailText)) return "FINANCE, ADMIN";
  if (/Segregation of Duties/i.test(detailText)) return "Peer Approver, MANAGEMENT_APPROVER, ADMIN";
  return undefined;
}

async function parseErrorResponse(res: Response, path: string, requestToken: string | null): Promise<never> {
  const text = await res.text();
  let data: unknown = {};
  try {
    data = text ? JSON.parse(text) : {};
  } catch {
    data = { detail: text };
  }
  const errObj = data as { detail?: string };
  if (res.status === 401 && !path.includes("/org/login") && typeof window !== "undefined") {
    if (requestToken === getToken()) {
      clearSession();
      window.dispatchEvent(new CustomEvent("abc-auth-expired", { detail: errObj.detail || "Session expired or revoked." }));
    }
  } else if (res.status === 403 && typeof window !== "undefined") {
    const detailText = errObj.detail || "";
    triggerRbacDenied(detailText || undefined, extractAuthorizedRoles(detailText));
  } else if (res.status === 429) {
    const retryAfter = res.headers.get("Retry-After");
    const rateMsg = errObj.detail || (retryAfter ? `Too many requests. Retry in ${retryAfter}s.` : "Too many requests. Please slow down.");
    throw new Error(rateMsg);
  }
  throw new Error(errObj.detail || `Request failed (${res.status})`);
}

export async function apiFetch<T = unknown>(path: string, options: ApiRequestInit = {}): Promise<T> {
  const { idempotencyKey, ...fetchOpts } = options;
  const resolvedPath = normalizeApiPath(path);
  const token = getToken();
  const method = (fetchOpts.method || "GET").toUpperCase();
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
    ...(fetchOpts.headers as Record<string, string> | undefined),
  };
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const isMutation = method === "POST" || method === "PUT" || method === "PATCH";
  const isAuthBypass = resolvedPath.includes("/org/login") || resolvedPath.includes("/org/change-password");
  if (isMutation && !isAuthBypass && !headers["Idempotency-Key"]) {
    headers["Idempotency-Key"] = idempotencyKey || createIdempotencyKey();
  }

  const res = await fetch(`${API_BASE}${resolvedPath}`, { ...fetchOpts, headers });
  if (!res.ok) {
    return parseErrorResponse(res, resolvedPath, token);
  }
  const text = await res.text();
  return (text ? JSON.parse(text) : {}) as T;
}

export async function apiUploadFile(projectId: number, entityType: string, file: File): Promise<UploadedAttachment> {
  const token = getToken();
  const form = new FormData();
  form.append("project_id", String(projectId));
  form.append("entity_type", entityType);
  form.append("file", file);

  const headers: Record<string, string> = {};
  if (token) {
    headers["Authorization"] = `Bearer ${token}`;
  }
  const uploadPath = `${API_V1_PREFIX}/files/upload`;
  const res = await fetch(`${API_BASE}${uploadPath}`, {
    method: "POST",
    headers,
    body: form,
  });
  if (!res.ok) {
    return parseErrorResponse(res, uploadPath, token);
  }
  return (await res.json()) as UploadedAttachment;
}

export async function openAttachment(ref: string): Promise<void> {
  if (!ref.startsWith("/api/files/") && !ref.startsWith("/api/v1/files/")) {
    window.open(ref, "_blank", "noopener,noreferrer");
    return;
  }
  const resolvedRef = normalizeApiPath(ref);
  const token = getToken();
  const res = await fetch(`${API_BASE}${resolvedRef}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!res.ok) {
    return parseErrorResponse(res, resolvedRef, token);
  }
  const blob = await res.blob();
  const blobUrl = URL.createObjectURL(blob);
  window.open(blobUrl, "_blank", "noopener,noreferrer");
  setTimeout(() => URL.revokeObjectURL(blobUrl), 60_000);
}

export function fmtAED(v: number | string | null | undefined): string {
  const n = Number(v || 0);
  return `AED ${n.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}
