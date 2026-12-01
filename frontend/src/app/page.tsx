"use client";

import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Building2,
  DollarSign,
  HardHat,
  KeyRound,
  LayoutDashboard,
  Lock,
  LogOut,
  PackageCheck,
  RefreshCw,
  ShieldCheck,
  ShoppingCart,
  Users,
} from "lucide-react";
import { apiFetch, clearSession, getStoredUser, getToken, PaginatedResponse, RbacDeniedDetail, SessionUser, setSession, unwrapList } from "@/lib/api";
import { BrandMark, Drawer, RbacDeniedModal } from "@/components/ui";
import { Stage1Baseline, Stage2Sourcing } from "@/components/Stages12";
import { Stage3Inventory, Stage4Execution } from "@/components/Stages34";
import { Stage5Finance, Stage6Closure } from "@/components/Stages56";
import { DashboardView, GovernanceView, UsersAndMastersView } from "@/components/GovernanceAndMasters";

/* eslint-disable @typescript-eslint/no-explicit-any */
type TabKey = "dashboard" | "stage1" | "stage2" | "stage3" | "stage4" | "stage5" | "stage6" | "governance" | "masters";

const NAV_ITEMS: { key: TabKey; label: string; badge?: string; roles?: string[]; icon: React.ReactNode }[] = [
  { key: "dashboard", label: "Control Dashboard", icon: <LayoutDashboard className="w-4 h-4" /> },
  { key: "stage1", label: "Baseline & BOQ", badge: "01", icon: <Building2 className="w-4 h-4" /> },
  { key: "stage2", label: "Demand & Sourcing", badge: "02", icon: <ShoppingCart className="w-4 h-4" /> },
  { key: "stage3", label: "GRN & Inventory", badge: "03", icon: <PackageCheck className="w-4 h-4" /> },
  { key: "stage4", label: "Execution & QC", badge: "04", icon: <HardHat className="w-4 h-4" /> },
  {
    key: "stage5",
    label: "Cost, Subcon & IPC",
    badge: "05",
    roles: ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "FINANCE"],
    icon: <DollarSign className="w-4 h-4" />,
  },
  { key: "stage6", label: "Project Closure", badge: "06", icon: <Lock className="w-4 h-4" /> },
  {
    key: "governance",
    label: "Approvals & Audit",
    roles: ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "PROCUREMENT_OFFICER", "FINANCE"],
    icon: <ShieldCheck className="w-4 h-4" />,
  },
  {
    key: "masters",
    label: "Users & Masters",
    roles: ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "PROCUREMENT_OFFICER", "STOREKEEPER", "FINANCE"],
    icon: <Users className="w-4 h-4" />,
  },
];

function canAccessTab(role: string | undefined, key: TabKey): boolean {
  const nav = NAV_ITEMS.find((n) => n.key === key);
  if (!nav?.roles) return true;
  return Boolean(role && nav.roles.includes(role));
}

export default function HomePage() {
  const [user, setUser] = useState<SessionUser | null>(null);
  const [sessionToken, setSessionToken] = useState<string | null>(null);
  const [accountEpoch, setAccountEpoch] = useState(0);
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [tab, setTab] = useState<TabKey>("dashboard");
  const [masterFocus, setMasterFocus] = useState<{ subTab: "users" | "customers" | "suppliers" | "materials" | "employees" | "warehouses" | "branches"; seq: number } | null>(null);
  const [selectedProjectId, setSelectedProjectId] = useState<number | null>(null);
  const [toast, setToast] = useState<{ msg: string; err: boolean } | null>(null);
  const [loading, setLoading] = useState(false);

  const [pwDrawerOpen, setPwDrawerOpen] = useState(false);
  const [curPw, setCurPw] = useState("");
  const [newPw, setNewPw] = useState("");
  const [rbacPopup, setRbacPopup] = useState<RbacDeniedDetail | null>(null);

  const [orgState, setOrgState] = useState<{ token: string | null; data: any }>({ token: null, data: {} });
  const [dashState, setDashState] = useState<{ token: string | null; data: any }>({ token: null, data: {} });
  const [s12State, setS12State] = useState<{ scopeKey: string; data: any }>({ scopeKey: "", data: {} });
  const [s34State, setS34State] = useState<{ scopeKey: string; data: any }>({ scopeKey: "", data: {} });
  const [s56State, setS56State] = useState<{ scopeKey: string; data: any }>({ scopeKey: "", data: {} });
  const [govState, setGovState] = useState<{ token: string | null; data: any }>({ token: null, data: { approvals: {}, audits: [] } });

  const loadSeqRef = useRef(0);
  const tabRef = useRef<TabKey>(tab);
  const selectedProjectIdRef = useRef<number | null>(selectedProjectId);
  const sessionTokenRef = useRef<string | null>(sessionToken);
  const userRef = useRef<SessionUser | null>(user);
  const accountEpochRef = useRef(accountEpoch);
  tabRef.current = tab;
  selectedProjectIdRef.current = selectedProjectId;
  sessionTokenRef.current = sessionToken;
  userRef.current = user;
  accountEpochRef.current = accountEpoch;

  const notify = useCallback((msg: string, err = false) => {
    setToast({ msg, err });
    setTimeout(() => setToast(null), 5000);
  }, []);

  const closePasswordDrawer = useCallback(() => {
    setCurPw("");
    setNewPw("");
    setPwDrawerOpen(false);
  }, []);

  const clearCachedWorkspaceData = useCallback(() => {
    setOrgState({ token: null, data: {} });
    setDashState({ token: null, data: {} });
    setS12State({ scopeKey: "", data: {} });
    setS34State({ scopeKey: "", data: {} });
    setS56State({ scopeKey: "", data: {} });
    setGovState({ token: null, data: { approvals: {}, audits: [] } });
  }, []);

  const resetSessionState = useCallback(
    (clearStorage = true) => {
      loadSeqRef.current += 1;
      if (clearStorage) {
        clearSession();
      }
      setAccountEpoch((n) => n + 1);
      setSessionToken(null);
      setUser(null);
      setSelectedProjectId(null);
      setMasterFocus(null);
      setRbacPopup(null);
      setLoading(false);
      closePasswordDrawer();
      clearCachedWorkspaceData();
    },
    [clearCachedWorkspaceData, closePasswordDrawer]
  );

  const loadWorkspace = useCallback(
    async (
      activeTab: TabKey,
      projId: number | null,
      activeRole?: string,
      isCancelled?: () => boolean,
      expectedAccount?: { userId: number; epoch: number }
    ) => {
      const reqToken = getToken();
      const storedUser = getStoredUser();
      const activeUserId = userRef.current?.user_id ?? null;
      const activeEpoch = accountEpochRef.current;
      if (
        Boolean(isCancelled?.()) ||
        !reqToken ||
        !storedUser ||
        activeUserId === null ||
        storedUser.user_id !== activeUserId ||
        (expectedAccount !== undefined &&
          (expectedAccount.userId !== activeUserId ||
            expectedAccount.userId !== storedUser.user_id ||
            expectedAccount.epoch !== activeEpoch)) ||
        projId !== selectedProjectIdRef.current ||
        activeTab !== tabRef.current
      ) {
        return;
      }
      const reqSeq = ++loadSeqRef.current;
      const scopeProjId = activeTab === "masters" ? null : projId;
      const scopeKey = `${reqToken}::${scopeProjId ?? "ALL"}`;
      const isStale = () =>
        Boolean(isCancelled?.()) ||
        reqSeq !== loadSeqRef.current ||
        getToken() !== reqToken ||
        getStoredUser()?.user_id !== activeUserId ||
        userRef.current?.user_id !== activeUserId ||
        accountEpochRef.current !== activeEpoch ||
        projId !== selectedProjectIdRef.current ||
        activeTab !== tabRef.current;

      setLoading(true);
      try {
        const q = projId ? `?project_id=${projId}` : "";
        const [orgData, dashData] = await Promise.all([
          apiFetch("/api/v1/org/bootstrap"),
          apiFetch("/api/v1/stage56/dashboard"),
        ]);
        if (isStale()) return;
        setOrgState({ token: reqToken, data: orgData });
        setDashState({ token: reqToken, data: dashData });

        if (activeTab === "stage1" || activeTab === "stage2") {
          const b12 = await apiFetch(`/api/v1/stage12/bundle${q}`);
          if (isStale()) return;
          setS12State({ scopeKey, data: b12 });
        } else if (activeTab === "stage3" || activeTab === "stage4") {
          const [b12, b34] = await Promise.all([apiFetch(`/api/v1/stage12/bundle${q}`), apiFetch(`/api/v1/stage34/bundle${q}`)]);
          if (isStale()) return;
          setS12State({ scopeKey, data: b12 });
          setS34State({ scopeKey, data: b34 });
        } else if (activeTab === "stage5" && canAccessTab(activeRole, "stage5")) {
          const [b12, b34, b56] = await Promise.all([
            apiFetch(`/api/v1/stage12/bundle${q}`),
            apiFetch(`/api/v1/stage34/bundle${q}`),
            apiFetch(`/api/v1/stage56/bundle${q}`),
          ]);
          if (isStale()) return;
          setS12State({ scopeKey, data: b12 });
          setS34State({ scopeKey, data: b34 });
          setS56State({ scopeKey, data: b56 });
        } else if (activeTab === "governance" && canAccessTab(activeRole, "governance")) {
          const approvals = await apiFetch("/api/v1/governance/approvals");
          let audits: any[] = [];
          let auditsTotal = 0;
          if (["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "FINANCE"].includes(activeRole || "")) {
            const auditRes = await apiFetch<any[] | PaginatedResponse<any>>("/api/v1/governance/audit-events?limit=50&offset=0");
            audits = unwrapList(auditRes);
            auditsTotal = Array.isArray(auditRes) ? auditRes.length : Number(auditRes?.total ?? audits.length);
          }
          if (isStale()) return;
          setGovState({ token: reqToken, data: { approvals, audits, auditsTotal } });
        } else if (activeTab === "masters" && canAccessTab(activeRole, "masters")) {
          const [b12, b34] = await Promise.all([apiFetch("/api/v1/stage12/bundle"), apiFetch("/api/v1/stage34/bundle")]);
          if (isStale()) return;
          setS12State({ scopeKey, data: b12 });
          setS34State({ scopeKey, data: b34 });
        }
      } catch (err: any) {
        if (!isStale()) {
          notify(err.message, true);
        }
      } finally {
        if (!isStale()) {
          setLoading(false);
        }
      }
    },
    [notify]
  );

  useEffect(() => {
    const onExpired = (ev: Event) => {
      const msg = (ev as CustomEvent<string>).detail || "Session expired or revoked. Please sign in again.";
      resetSessionState(true);
      notify(msg, true);
    };
    window.addEventListener("abc-auth-expired", onExpired);
    return () => window.removeEventListener("abc-auth-expired", onExpired);
  }, [notify, resetSessionState]);

  useEffect(() => {
    const onRbacDenied = (ev: Event) => {
      const detail = (ev as CustomEvent<RbacDeniedDetail>).detail;
      if (detail) {
        setRbacPopup(detail);
      }
    };
    window.addEventListener("abc-rbac-denied", onRbacDenied);
    return () => window.removeEventListener("abc-rbac-denied", onRbacDenied);
  }, []);

  useEffect(() => {
    const onStorage = (ev: StorageEvent) => {
      if (ev.key !== null && ev.key !== "abc_erp_token" && ev.key !== "abc_erp_user") return;
      const nextToken = getToken();
      const nextUser = getStoredUser();

      if (!nextToken || !nextUser) {
        if (sessionTokenRef.current || userRef.current) {
          resetSessionState(false);
        }
        return;
      }

      const prevToken = sessionTokenRef.current;
      const prevUser = userRef.current;
      const accountChanged =
        nextUser.user_id !== prevUser?.user_id || nextUser.role !== prevUser?.role;
      if (nextToken !== prevToken || accountChanged) {
        loadSeqRef.current += 1;
        setLoading(false);
        closePasswordDrawer();
        clearCachedWorkspaceData();
        if (accountChanged) {
          setSelectedProjectId(null);
          setAccountEpoch((n) => n + 1);
        }
        setSessionToken(nextToken);
        setUser(nextUser);
      }
    };

    window.addEventListener("storage", onStorage);
    return () => window.removeEventListener("storage", onStorage);
  }, [clearCachedWorkspaceData, closePasswordDrawer, resetSessionState]);

  useEffect(() => {
    const tok = getToken();
    const u = getStoredUser();
    if (u && tok) {
      setSessionToken(tok);
      setUser(u);
    }
  }, []);

  const userId = user?.user_id;
  const userRole = user?.role;

  useEffect(() => {
    if (!userId || !sessionToken || !getToken()) return;
    let cancelled = false;
    const safeTab = canAccessTab(userRole, tab) ? tab : "dashboard";
    if (safeTab !== tab) {
      setTab(safeTab);
      return;
    }
    loadWorkspace(safeTab, selectedProjectId, userRole, () => cancelled);
    return () => {
      cancelled = true;
    };
  }, [userId, userRole, sessionToken, tab, selectedProjectId, loadWorkspace]);

  async function handleLogin(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res: any = await apiFetch("/api/v1/org/login", {
        method: "POST",
        body: JSON.stringify({ email, password }),
      });
      setSession(res.access_token, res.user);
      setAccountEpoch((n) => n + 1);
      setSessionToken(res.access_token);
      setUser(res.user);
      setPassword("");
      setTab("dashboard");
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function handleChangePassword(e: React.FormEvent) {
    e.preventDefault();
    try {
      const res: any = await apiFetch("/api/v1/org/change-password", {
        method: "POST",
        body: JSON.stringify({ current_password: curPw, new_password: newPw }),
      });
      if (user && res.access_token) {
        setSession(res.access_token, user);
        setSessionToken(res.access_token);
      }
      closePasswordDrawer();
      notify("Password updated and older sessions invalidated.");
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  function logout() {
    resetSessionState();
  }

  const org = sessionToken && orgState.token === sessionToken ? orgState.data : {};
  const dashboard = sessionToken && dashState.token === sessionToken ? dashState.data : {};
  const gov = sessionToken && govState.token === sessionToken ? govState.data : { approvals: {}, audits: [] };
  const activeScopeKey = `${sessionToken ?? ""}::${(tab === "masters" ? null : selectedProjectId) ?? "ALL"}`;
  const s12 = s12State.scopeKey === activeScopeKey ? s12State.data : {};
  const s34 = s34State.scopeKey === activeScopeKey ? s34State.data : {};
  const s56 = s56State.scopeKey === activeScopeKey ? s56State.data : {};

  const visibleNavItems = useMemo(
    () => NAV_ITEMS.filter((item) => canAccessTab(user?.role, item.key)),
    [user?.role]
  );

  if (!user) {
    return (
      <div className="min-h-screen bg-[#15191E] flex items-center justify-center p-6">
        <div className="w-full max-w-4xl grid grid-cols-1 md:grid-cols-2 bg-white rounded-2xl overflow-hidden shadow-2xl border border-[#2A3038]">
          <div className="bg-[#1C2128] text-[#EDE8DF] p-8 flex flex-col justify-between">
            <div>
              <div className="flex items-center gap-3">
                <BrandMark className="w-10 h-10" />
                <div>
                  <div className="text-base font-bold tracking-tight text-white">ACTION BUILDERS</div>
                  <div className="text-xs text-[#C26D2D] font-semibold uppercase tracking-wider">Construction ERP</div>
                </div>
              </div>
              <h1 className="text-2xl font-bold text-white mt-8 leading-snug">
                Commercial baseline to project closure, governed in one place.
              </h1>
              <p className="text-sm text-[#9DA4B0] mt-3 leading-relaxed">
                Centralized workspace for UAE construction operations — BOQ baselines, time-phased material demand, quarantine GRNs, overlap-safe site execution, 3-way match, and Client IPC billing.
              </p>
            </div>
            <div className="pt-6 border-t border-[#2A3038] text-xs text-[#8C93A0] font-mono">
              AED · 5% UAE VAT · Role & Project Scoped
            </div>
          </div>

          <div className="p-8 space-y-6 bg-[#FAF8F4] flex flex-col justify-center">
            <div>
              <h2 className="text-xl font-bold text-[#171A1F]">Authorized Staff Sign In</h2>
              <p className="text-xs text-[#6A717D] mt-0.5">Enter your assigned corporate ID and password</p>
            </div>

            {toast && (
              <div className={`p-3 rounded-xl text-sm border ${toast.err ? "bg-[#FEECEB] border-[#FACAC7] text-[#B42318]" : "bg-[#E8F5EE] border-[#CBEAD8] text-[#146C43]"}`}>
                {toast.msg}
              </div>
            )}

            <form onSubmit={handleLogin} className="space-y-4">
              <div>
                <label className="block text-xs font-semibold text-[#5D6470] mb-1">Work Email</label>
                <input
                  type="email"
                  required
                  autoComplete="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="name@actionbuilders.ae"
                  className="input-field"
                />
              </div>
              <div>
                <label className="block text-xs font-semibold text-[#5D6470] mb-1">Password</label>
                <input
                  type="password"
                  required
                  autoComplete="current-password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Enter password"
                  className="input-field"
                />
              </div>
              <button className="btn-copper w-full py-2.5 text-sm">Enter Workspace</button>
            </form>

            <div className="pt-4 border-t border-[#E4DED3] text-xs text-[#6A717D]">
              Access is restricted to authorized Action Builders staff. Contact your System Administrator for new credentials or password resets.
            </div>
          </div>
        </div>
      </div>
    );
  }

  const projects = org.projects || [];
  const activeNav = NAV_ITEMS.find((n) => n.key === tab);

  const pendingActions = dashboard?.pending_actions;
  const showFinanceAlerts = (user.role === "ADMIN" || user.role === "FINANCE") && (pendingActions?.total ?? 0) > 0;

  function openMastersSection(subTab: "users" | "customers" | "suppliers" | "materials" | "employees" | "warehouses" | "branches") {
    setTab("masters");
    setMasterFocus((prev) => ({ subTab, seq: (prev?.seq ?? 0) + 1 }));
  }

  return (
    <div className="min-h-screen flex bg-[#F5F2EC] text-[#171A1F]">
      <aside className="w-64 bg-[#15191E] text-[#EDE8DF] flex flex-col shrink-0 border-r border-[#252A32]">
        <div className="px-5 py-5 border-b border-[#252A32] flex items-center gap-3">
          <BrandMark className="w-8 h-8 shrink-0" />
          <div>
            <div className="text-sm font-bold tracking-tight text-white">ACTION BUILDERS</div>
            <div className="text-[11px] text-[#C26D2D] font-semibold">Construction ERP</div>
          </div>
        </div>

        <nav className="flex-1 p-3 space-y-1">
          {visibleNavItems.map((item) => {
            const active = tab === item.key;
            return (
              <button
                key={item.key}
                onClick={() => setTab(item.key)}
                className={`w-full flex items-center justify-between px-3 py-2.5 rounded-xl text-[13px] font-medium transition ${
                  active ? "bg-[#C26D2D] text-white shadow-sm" : "text-[#B5BBC4] hover:bg-[#1E242B] hover:text-white"
                }`}
              >
                <span className="flex items-center gap-2.5">
                  {item.icon}
                  <span>{item.label}</span>
                </span>
                {item.badge && (
                  <span className={`font-mono text-[10px] px-1.5 py-0.5 rounded ${active ? "bg-black/20 text-white" : "bg-[#222830] text-[#8E96A2]"}`}>
                    {item.badge}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="p-4 border-t border-[#252A32] bg-[#12151A] text-xs space-y-2">
          <div>
            <div className="font-semibold text-white truncate">{user.full_name}</div>
            <div className="font-mono text-[11px] text-[#C26D2D]">{user.role}</div>
          </div>
          <div className="flex items-center justify-between pt-1">
            <button onClick={() => setPwDrawerOpen(true)} className="flex items-center gap-1.5 text-[#8E96A2] hover:text-white">
              <KeyRound className="w-3.5 h-3.5" /> Password
            </button>
            <button onClick={logout} className="flex items-center gap-1.5 text-[#8E96A2] hover:text-white">
              <LogOut className="w-3.5 h-3.5" /> Sign Out
            </button>
          </div>
        </div>
      </aside>

      <div className="flex-1 flex flex-col min-w-0">
        <header className="bg-white/85 backdrop-blur border-b border-[#E4DED3] px-6 py-3.5 flex flex-wrap items-center justify-between gap-4 sticky top-0 z-20">
          <div>
            <div className="flex items-center gap-2">
              {activeNav?.badge && (
                <span className="font-mono text-xs font-bold px-2 py-0.5 rounded bg-[#FDF3E3] text-[#C26D2D] border border-[#F5DCB2]">
                  STAGE {activeNav.badge}
                </span>
              )}
              <h1 className="text-lg font-bold text-[#171A1F] tracking-tight">{activeNav?.label}</h1>
            </div>
            <p className="text-xs text-[#6A717D]">Action Builders Construction LLC · AED · 5% VAT</p>
          </div>

          <div className="flex items-center gap-3">
            <select
              value={selectedProjectId ?? ""}
              onChange={(e) => setSelectedProjectId(e.target.value ? Number(e.target.value) : null)}
              className="bg-[#FAF8F4] border border-[#D5CCC0] rounded-lg px-3 py-1.5 text-xs font-medium text-[#171A1F]"
            >
              <option value="">Assigned Projects ({projects.length})</option>
              {projects.map((p: any) => (
                <option key={p.project_id} value={p.project_id}>
                  {p.project_code} — {p.project_name}
                </option>
              ))}
            </select>
            <button onClick={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })} className="btn-secondary">
              <RefreshCw className={`w-3.5 h-3.5 ${loading ? "animate-spin" : ""}`} /> Refresh
            </button>
          </div>
        </header>

        <main className="flex-1 p-6 max-w-[1440px] w-full mx-auto">
          {toast && (
            <div className={`mb-5 p-3.5 rounded-xl text-sm font-medium border ${toast.err ? "bg-[#FEECEB] border-[#FACAC7] text-[#B42318]" : "bg-[#E8F5EE] border-[#CBEAD8] text-[#146C43]"}`}>
              {toast.msg}
            </div>
          )}

          {showFinanceAlerts && (
            <div className="mb-5 p-4 rounded-xl bg-[#FDF3E3] border border-[#F5DCB2] text-[#7A4409] flex flex-wrap items-center justify-between gap-3">
              <div className="space-y-1 text-xs">
                <div className="font-bold text-sm text-[#171A1F]">Finance & Admin Master Review Required</div>
                <div className="flex flex-wrap gap-x-4 gap-y-1">
                  {(pendingActions.employee_rates?.length ?? 0) > 0 && (
                    <span>
                      <strong>{pendingActions.employee_rates.length}</strong> worker(s) awaiting hourly rate setup (
                      {pendingActions.employee_rates.slice(0, 2).map((e: any) => `${e.employee_code} ${e.full_name}`).join(", ")}
                      {pendingActions.employee_rates.length > 2 ? ", ..." : ""})
                    </span>
                  )}
                  {(pendingActions.client_terms?.length ?? 0) > 0 && (
                    <span><strong>{pendingActions.client_terms.length}</strong> client(s) awaiting TRN / billing terms</span>
                  )}
                  {(pendingActions.supplier_verifications?.length ?? 0) > 0 && (
                    <span><strong>{pendingActions.supplier_verifications.length}</strong> supplier(s) awaiting TRN verification</span>
                  )}
                  {(pendingActions.material_rates?.length ?? 0) > 0 && (
                    <span><strong>{pendingActions.material_rates.length}</strong> material(s) awaiting standard rate</span>
                  )}
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {(pendingActions.employee_rates?.length ?? 0) > 0 && (
                  <button onClick={() => openMastersSection("employees")} className="btn-copper py-1.5 px-3 text-xs">
                    Set Hourly Rates
                  </button>
                )}
                {(pendingActions.client_terms?.length ?? 0) > 0 && (
                  <button onClick={() => openMastersSection("customers")} className="btn-secondary py-1.5 px-3 text-xs">
                    Review Clients
                  </button>
                )}
                {(pendingActions.supplier_verifications?.length ?? 0) > 0 && (
                  <button onClick={() => openMastersSection("suppliers")} className="btn-secondary py-1.5 px-3 text-xs">
                    Verify Suppliers
                  </button>
                )}
                {(pendingActions.material_rates?.length ?? 0) > 0 && (
                  <button onClick={() => openMastersSection("materials")} className="btn-secondary py-1.5 px-3 text-xs">
                    Review Materials
                  </button>
                )}
              </div>
            </div>
          )}

          {tab === "dashboard" && (
            <DashboardView
              dashboard={dashboard}
              canViewStage5={canAccessTab(user.role, "stage5")}
              onSelectTab={setTab}
            />
          )}
          {tab === "stage1" && (
            <Stage1Baseline
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              selectedProjectId={selectedProjectId}
              projects={projects}
              sites={org.sites || []}
              customers={org.customers || []}
              branches={org.branches || []}
              users={org.users || []}
              materials={s12.materials || []}
              suppliers={s12.suppliers || []}
              boqs={s12.boqs || []}
              activities={s12.activities || []}
              requirements={s12.requirements || []}
              prs={s12.prs || []}
              quotes={s12.quotes || []}
              lpos={s12.lpos || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "stage2" && (
            <Stage2Sourcing
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              selectedProjectId={selectedProjectId}
              projects={projects}
              sites={org.sites || []}
              customers={org.customers || []}
              branches={org.branches || []}
              users={org.users || []}
              materials={s12.materials || []}
              suppliers={s12.suppliers || []}
              boqs={s12.boqs || []}
              activities={s12.activities || []}
              requirements={s12.requirements || []}
              prs={s12.prs || []}
              quotes={s12.quotes || []}
              lpos={s12.lpos || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "stage3" && (
            <Stage3Inventory
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              selectedProjectId={selectedProjectId}
              projects={projects}
              lpos={s12.lpos || []}
              warehouses={org.warehouses || []}
              locations={org.locations || []}
              materials={s12.materials || []}
              grns={s34.grns || []}
              stockLedger={s34.stock_ledger || []}
              stockLedgerTotal={s34.pagination?.totals?.stock_ledger}
              workOrders={s34.work_orders || []}
              activities={s12.activities || []}
              employees={s34.employees || []}
              assignments={s34.assignments || []}
              dailyProgress={s34.daily_progress || []}
              inspections={s34.inspections || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "stage4" && (
            <Stage4Execution
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              selectedProjectId={selectedProjectId}
              projects={projects}
              lpos={s12.lpos || []}
              warehouses={org.warehouses || []}
              locations={org.locations || []}
              materials={s12.materials || []}
              grns={s34.grns || []}
              stockLedger={s34.stock_ledger || []}
              stockLedgerTotal={s34.pagination?.totals?.stock_ledger}
              workOrders={s34.work_orders || []}
              activities={s12.activities || []}
              employees={s34.employees || []}
              assignments={s34.assignments || []}
              dailyProgress={s34.daily_progress || []}
              inspections={s34.inspections || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "stage5" && canAccessTab(user.role, "stage5") && (
            <Stage5Finance
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              selectedProjectId={selectedProjectId}
              projects={projects}
              materials={s12.materials || []}
              suppliers={s12.suppliers || []}
              lpos={s12.lpos || []}
              grns={s34.grns || []}
              reconciliations={s56.reconciliations || []}
              subcontracts={s56.subcontracts || []}
              subCerts={s56.subcontract_certificates || []}
              supplierInvoices={s56.supplier_invoices || []}
              clientIpcs={s56.client_ipcs || []}
              payments={s56.payments || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "stage6" && (
            <Stage6Closure
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              projects={projects}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
          {tab === "governance" && canAccessTab(user.role, "governance") && (
            <GovernanceView
              approvals={gov.approvals}
              audits={gov.audits || []}
              auditsTotal={gov.auditsTotal}
              onLoadMoreAudits={async () => {
                const activeEpoch = accountEpochRef.current;
                const activeUid = user?.user_id;
                const currentLen = (gov.audits || []).length;
                try {
                  const res = await apiFetch<any[] | PaginatedResponse<any>>(`/api/v1/governance/audit-events?limit=50&offset=${currentLen}`);
                  if (accountEpochRef.current !== activeEpoch || userRef.current?.user_id !== activeUid) return;
                  const nextItems = unwrapList(res);
                  const nextTotal = Array.isArray(res) ? currentLen + nextItems.length : Number(res?.total ?? currentLen + nextItems.length);
                  setGovState((prev) =>
                    prev.data
                      ? { ...prev, data: { ...prev.data, audits: [...(prev.data.audits || []), ...nextItems], auditsTotal: nextTotal } }
                      : prev
                  );
                } catch (err: any) {
                  notify(err.message, true);
                }
              }}
            />
          )}
          {tab === "masters" && canAccessTab(user.role, "masters") && (
            <UsersAndMastersView
              key={`${user.user_id}:${accountEpoch}`}
              currentUser={user}
              focusSubTab={masterFocus}
              users={org.users || []}
              customers={org.customers || []}
              suppliers={s12.suppliers || []}
              materials={s12.materials || []}
              employees={s34.employees || []}
              warehouses={org.warehouses || []}
              branches={org.branches || []}
              onRefresh={() => loadWorkspace(tab, selectedProjectId, user.role, undefined, { userId: user.user_id, epoch: accountEpoch })}
              notify={notify}
            />
          )}
        </main>
      </div>

      <Drawer open={pwDrawerOpen} onClose={closePasswordDrawer} title="Change Account Password" subtitle="Updates your password and revokes older active tokens">
        <form onSubmit={handleChangePassword} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Current Password</label>
            <input type="password" required value={curPw} onChange={(e) => setCurPw(e.target.value)} className="input-field" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">New Password (8+ chars, mixed case/number/symbol)</label>
            <input type="password" required value={newPw} onChange={(e) => setNewPw(e.target.value)} className="input-field" />
          </div>
          <button className="btn-copper w-full py-2.5">Update Password</button>
        </form>
      </Drawer>

      <RbacDeniedModal
        open={Boolean(rbacPopup)}
        onClose={() => setRbacPopup(null)}
        message={rbacPopup?.message || "Due to role-based access, you can't do this. Contact the authorized account."}
        authorizedRoles={rbacPopup?.authorizedRoles}
        reason={rbacPopup?.reason}
      />
    </div>
  );
}
