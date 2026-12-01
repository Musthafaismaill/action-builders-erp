"use client";

import React, { useRef, useState } from "react";
import { AlertTriangle, Lock, Plus, UserCog } from "lucide-react";
import { apiFetch, fmtAED, SessionUser, triggerRbacDenied } from "@/lib/api";
import { Drawer, EmptyState, SectionCard, StatTile, StatusBadge } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
export function DashboardView({
  dashboard,
  canViewStage5 = true,
  onSelectTab,
}: {
  dashboard: any;
  canViewStage5?: boolean;
  onSelectTab: (tab: any) => void;
}) {
  const s = dashboard?.summary || {};
  const projects = dashboard?.projects || [];

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-3 xl:grid-cols-6 gap-4">
        <StatTile label="Assigned Projects" value={s.total_projects ?? 0} sub={`${s.pending_approvals ?? 0} pending approvals`} accent="default" />
        <StatTile label="Contract Value" value={fmtAED(s.total_contract_value)} accent="copper" />
        <StatTile label="Committed Cost" value={fmtAED(s.total_commitments)} sub="LPO + Subcontracts" accent="copper" />
        <StatTile label="Actual Cost" value={fmtAED(s.total_actual_cost)} sub="Issued Mat + Labour/Eq" accent="crimson" />
        <StatTile label="Certified IPC" value={fmtAED(s.total_certified_ipc)} accent="forest" />
        <StatTile label="Cash Collected" value={fmtAED(s.total_cash_collected)} accent="forest" />
      </div>

      <SectionCard
        title="Project Control Dashboard"
        subtitle="Real-time view of Progress · Baseline · Commitments · Actual Cost · Certified IPC · Cash"
        actions={
          <>
            <button onClick={() => onSelectTab("stage1")} className="btn-secondary">Stage 1: Baseline</button>
            <button onClick={() => onSelectTab("stage2")} className="btn-secondary">Stage 2: Demand & LPO</button>
            {canViewStage5 && (
              <button onClick={() => onSelectTab("stage5")} className="btn-copper">Stage 5: Client IPC</button>
            )}
          </>
        }
      >
        {projects.length === 0 ? <EmptyState text="No projects registered or assigned to your account yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">Code</th>
                  <th className="py-2.5 px-3">Project Name</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3 text-right">Contract</th>
                  <th className="py-2.5 px-3 text-right">Baseline Cost</th>
                  <th className="py-2.5 px-3 text-right">Committed</th>
                  <th className="py-2.5 px-3 text-right">Actual Cost</th>
                  <th className="py-2.5 px-3 text-right">Certified IPC</th>
                  <th className="py-2.5 px-3">Execution</th>
                </tr>
              </thead>
              <tbody>
                {projects.map((p: any) => (
                  <tr key={p.project_id} className="border-b border-[#EFEAE0] last:border-0 hover:bg-[#FAF8F4]">
                    <td className="py-3 px-3 font-mono text-xs font-semibold text-[#C26D2D]">{p.project_code}</td>
                    <td className="py-3 px-3 font-semibold text-[#171A1F]">{p.project_name}</td>
                    <td className="py-3 px-3"><StatusBadge status={p.status} /></td>
                    <td className="py-3 px-3 text-right tabular-nums font-medium">{fmtAED(p.contract_value)}</td>
                    <td className="py-3 px-3 text-right tabular-nums">{fmtAED(p.baseline_cost)}</td>
                    <td className="py-3 px-3 text-right tabular-nums text-[#9A5B13] font-medium">{fmtAED(p.committed_cost)}</td>
                    <td className="py-3 px-3 text-right tabular-nums text-[#B42318] font-medium">{fmtAED(p.actual_cost)}</td>
                    <td className="py-3 px-3 text-right tabular-nums text-[#146C43] font-medium">{fmtAED(p.certified_ipc)}</td>
                    <td className="py-3 px-3 w-36">
                      <div className="flex justify-between text-xs tabular-nums mb-1">
                        <span className="font-semibold">{p.progress_pct}%</span>
                      </div>
                      <div className="w-full h-1.5 bg-[#EDE8DF] rounded-full overflow-hidden">
                        <div className="h-full bg-[#C26D2D]" style={{ width: `${Math.min(100, p.progress_pct)}%` }} />
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>
    </div>
  );
}

export function GovernanceView({
  approvals,
  audits,
  auditsTotal,
  onLoadMoreAudits,
}: {
  approvals: any;
  audits: any[];
  auditsTotal?: number;
  onLoadMoreAudits?: () => void | Promise<void>;
}) {
  const reqs = approvals?.requests || [];
  const actions = approvals?.actions || [];
  const totalAudits = Math.max(auditsTotal ?? audits.length, audits.length);
  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      <SectionCard title={`Approval Requests & Decisions (${reqs.length})`} subtitle="Live workflow queue across BOQ, PR, LPO, Variance, IPC & Closure">
        {reqs.length === 0 ? <EmptyState text="No approval requests logged yet." /> : (
          <div className="space-y-2 max-h-[540px] overflow-y-auto">
            {reqs.map((r: any) => {
              const act = actions.find((a: any) => a.approval_id === r.approval_id);
              return (
                <div key={r.approval_id} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] flex justify-between items-center text-sm">
                  <div>
                    <div className="font-semibold text-[#171A1F]">{r.workflow_type.replaceAll("_", " ")}</div>
                    <div className="font-mono text-xs text-[#6A717D]">
                      {r.entity_type} #{r.entity_id} · Step: {r.current_step}
                      {act?.comments ? ` · "${act.comments}"` : ""}
                    </div>
                  </div>
                  <StatusBadge status={r.status} />
                </div>
              );
            })}
          </div>
        )}
      </SectionCard>

      <SectionCard
        title={`Immutable Audit Event Log (${audits.length}${totalAudits > audits.length ? ` of ${totalAudits}` : ""})`}
        subtitle="Actor, action, before/after state snapshots & UTC timestamp"
      >
        {audits.length === 0 ? <EmptyState text="No audit events visible for your role or logged yet." /> : (
          <div>
            <div className="space-y-2 max-h-[540px] overflow-y-auto">
              {audits.map((a: any) => (
                <details key={a.audit_id} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] text-xs">
                  <summary className="cursor-pointer flex items-center justify-between font-semibold text-[#171A1F]">
                    <span>{a.action} · <span className="font-mono text-[#C26D2D]">{a.entity_type} #{a.entity_id}</span></span>
                    <span className="font-mono text-[11px] text-[#6A717D]">Actor #{a.actor_id ?? "SYS"} · {a.event_at_utc}</span>
                  </summary>
                  <pre className="mt-2 p-2 rounded bg-[#15191E] text-[#EDE8DF] font-mono text-[11px] overflow-x-auto">
                    {JSON.stringify({ before: a.before_json, after: a.after_json }, null, 2)}
                  </pre>
                </details>
              ))}
            </div>
            {audits.length < totalAudits && onLoadMoreAudits && (
              <div className="mt-3 flex justify-end">
                <button type="button" onClick={onLoadMoreAudits} className="btn-secondary text-xs py-1 px-3">
                  Load More Audit Events ({totalAudits - audits.length} remaining)
                </button>
              </div>
            )}
          </div>
        )}
      </SectionCard>
    </div>
  );
}

const ROLE_OPTIONS = [
  "PROJECT_MANAGER",
  "ESTIMATOR_QS",
  "SITE_ENGINEER",
  "SITE_SUPERVISOR",
  "PROCUREMENT_OFFICER",
  "STOREKEEPER",
  "QA_QC_INSPECTOR",
  "FINANCE",
  "MANAGEMENT_APPROVER",
  "ADMIN",
];

type MasterSubTab = "users" | "customers" | "suppliers" | "materials" | "employees" | "warehouses" | "branches";

const SINGULAR_LABEL: Record<MasterSubTab, string> = {
  users: "Staff User",
  customers: "Client",
  suppliers: "Supplier",
  materials: "Material",
  employees: "Employee",
  warehouses: "Warehouse",
  branches: "Branch",
};

const AUTHORIZED_CREATE: Record<MasterSubTab, string> = {
  users: "ADMIN",
  customers: "FINANCE, PROJECT_MANAGER, ADMIN",
  suppliers: "PROCUREMENT_OFFICER, FINANCE, ADMIN",
  materials: "PROCUREMENT_OFFICER, ESTIMATOR_QS, STOREKEEPER, FINANCE, ADMIN",
  employees: "PROJECT_MANAGER, FINANCE, ADMIN",
  warehouses: "STOREKEEPER, PROJECT_MANAGER, ADMIN",
  branches: "ADMIN",
};

const AUTHORIZED_EDIT: Record<MasterSubTab, string> = {
  users: "ADMIN",
  customers: "FINANCE, ADMIN",
  suppliers: "PROCUREMENT_OFFICER, FINANCE, ADMIN",
  materials: "PROCUREMENT_OFFICER, ESTIMATOR_QS, STOREKEEPER, FINANCE, ADMIN",
  employees: "PROJECT_MANAGER, FINANCE, ADMIN",
  warehouses: "STOREKEEPER, PROJECT_MANAGER, ADMIN",
  branches: "ADMIN",
};

function RestrictedManageButton({ label, authorizedRoles }: { label: string; authorizedRoles: string }) {
  return (
    <button
      type="button"
      onClick={() => triggerRbacDenied(`You do not have permission to modify ${label}.`, authorizedRoles)}
      className="btn-secondary py-1 px-2.5 text-xs opacity-70"
      title={`Authorized accounts: ${authorizedRoles}`}
    >
      <Lock className="w-3 h-3 text-[#B42318]" /> Restricted
    </button>
  );
}

function LockedFieldNotice({
  text,
  authorizedRoles,
  tone = "warm",
}: {
  text: string;
  authorizedRoles: string;
  tone?: "warm" | "amber";
}) {
  const cls =
    tone === "amber"
      ? "bg-[#FDF3E3] border-[#F5DCB2] text-[#7A4409] hover:bg-[#FBEAD0]"
      : "bg-[#FAF8F4] border-[#E4DED3] text-[#5D6470] hover:bg-[#F2EFE9]";
  return (
    <button
      type="button"
      onClick={() => triggerRbacDenied(text, authorizedRoles)}
      className={`w-full text-left p-3 rounded-lg border text-xs flex items-start gap-2 transition cursor-pointer ${cls}`}
    >
      <Lock className="w-3.5 h-3.5 mt-0.5 shrink-0 text-[#B42318]" />
      <span>{text}</span>
    </button>
  );
}

export function UsersAndMastersView({
  currentUser,
  focusSubTab = null,
  users,
  customers,
  suppliers,
  materials,
  employees,
  warehouses,
  branches,
  onRefresh,
  notify,
}: {
  currentUser: SessionUser;
  focusSubTab?: { subTab: MasterSubTab; seq: number } | null;
  users: any[];
  customers: any[];
  suppliers: any[];
  materials: any[];
  employees: any[];
  warehouses: any[];
  branches: any[];
  onRefresh: () => void;
  notify: (m: string, err?: boolean) => void;
}) {
  const role = currentUser.role;
  const isUserAdmin = role === "ADMIN";
  const isFinanceOrAdmin = role === "ADMIN" || role === "FINANCE";
  const canCreateCustomer = isFinanceOrAdmin || role === "PROJECT_MANAGER";
  const canEditCustomer = isFinanceOrAdmin;
  const canManageSupplier = isFinanceOrAdmin || role === "PROCUREMENT_OFFICER";
  const canVerifySupplierFinance = isFinanceOrAdmin;
  const canManageMaterial =
    isFinanceOrAdmin || role === "PROCUREMENT_OFFICER" || role === "ESTIMATOR_QS" || role === "STOREKEEPER";
  const canPriceMaterial = isFinanceOrAdmin || role === "ESTIMATOR_QS";
  const canManageEmployee = isFinanceOrAdmin || role === "PROJECT_MANAGER";
  const canEditEmployeeRate = isFinanceOrAdmin;
  const canManageWarehouse = isUserAdmin || role === "STOREKEEPER" || role === "PROJECT_MANAGER";
  const canManageBranch = isUserAdmin;

  const defaultTab: MasterSubTab = isUserAdmin
    ? "users"
    : role === "PROCUREMENT_OFFICER"
    ? "suppliers"
    : role === "ESTIMATOR_QS" || role === "STOREKEEPER"
    ? "materials"
    : "customers";

  const [subTab, setSubTab] = useState<MasterSubTab>(focusSubTab?.subTab ?? defaultTab);
  const [lastFocusSeq, setLastFocusSeq] = useState<number>(focusSubTab?.seq ?? 0);
  const [drawerOpen, setDrawerOpen] = useState(false);
  const [editRecord, setEditRecord] = useState<any>(null);
  const drawerInstanceRef = useRef(0);
  const [drawerInstanceId, setDrawerInstanceId] = useState(0);
  const [pendingInstanceId, setPendingInstanceId] = useState<number | null>(null);
  const isSubmitting = pendingInstanceId !== null && pendingInstanceId === drawerInstanceId;

  if (focusSubTab && focusSubTab.seq !== lastFocusSeq) {
    setLastFocusSeq(focusSubTab.seq);
    setSubTab(focusSubTab.subTab);
    setEditRecord(null);
    setDrawerOpen(false);
  }

  const [uEmail, setUEmail] = useState("");
  const [uName, setUName] = useState("");
  const [uPass, setUPass] = useState("");
  const [uRole, setURole] = useState("PROJECT_MANAGER");
  const [uActive, setUActive] = useState(true);

  const [cCode, setCCode] = useState("");
  const [cName, setCName] = useState("");
  const [cTrn, setCTrn] = useState("");
  const [cTerms, setCTerms] = useState("Net 30 Days");
  const [cStatus, setCStatus] = useState("ACTIVE");

  const [sCode, setSCode] = useState("");
  const [sName, setSName] = useState("");
  const [sSub, setSSub] = useState(false);
  const [sTrnStatus, setSTrnStatus] = useState("VERIFIED");
  const [sTerms, setSTerms] = useState("Net 30 Days");
  const [sApproval, setSApproval] = useState("APPROVED");

  const [mCode, setMCode] = useState("");
  const [mDesc, setMDesc] = useState("");
  const [mUom, setMUom] = useState("Kg");
  const [mTrack, setMTrack] = useState("STANDARD");
  const [mRate, setMRate] = useState("10");
  const [mWaste, setMWaste] = useState("3");
  const [mTol, setMTol] = useState("2");
  const [mStatus, setMStatus] = useState("ACTIVE");

  const [eCode, setECode] = useState("");
  const [eName, setEName] = useState("");
  const [eTrade, setETrade] = useState("Mason");
  const [eType, setEType] = useState("DIRECT_PERMANENT");
  const [eBranchId, setEBranchId] = useState("");
  const [eRate, setERate] = useState("30");
  const [eStatus, setEStatus] = useState("ACTIVE");

  const [wCode, setWCode] = useState("");
  const [wName, setWName] = useState("");
  const [wType, setWType] = useState("MAIN_YARD");
  const [wBranchId, setWBranchId] = useState("");
  const [wStatus, setWStatus] = useState("ACTIVE");

  const [bCode, setBCode] = useState("");
  const [bName, setBName] = useState("");
  const [bStatus, setBStatus] = useState("ACTIVE");

  function nextDrawerInstance() {
    const next = drawerInstanceRef.current + 1;
    drawerInstanceRef.current = next;
    setDrawerInstanceId(next);
    setPendingInstanceId(null);
  }

  function canAddForTab(tabKey: MasterSubTab): boolean {
    if (tabKey === "users") return isUserAdmin;
    if (tabKey === "customers") return canCreateCustomer;
    if (tabKey === "suppliers") return canManageSupplier;
    if (tabKey === "materials") return canManageMaterial;
    if (tabKey === "employees") return canManageEmployee;
    if (tabKey === "warehouses") return canManageWarehouse;
    return canManageBranch;
  }

  function openAddDrawer() {
    nextDrawerInstance();
    setEditRecord(null);
    setUEmail("");
    setUName("");
    setUPass("");
    setURole("PROJECT_MANAGER");
    setUActive(true);

    setCCode("");
    setCName("");
    setCTrn("");
    setCTerms("Net 30 Days");
    setCStatus("ACTIVE");

    setSCode("");
    setSName("");
    setSSub(false);
    setSTrnStatus(canVerifySupplierFinance ? "VERIFIED" : "PENDING");
    setSTerms(canVerifySupplierFinance ? "Net 30 Days" : "Pending Finance Review");
    setSApproval(canVerifySupplierFinance ? "APPROVED" : "PENDING_FINANCE");

    setMCode("");
    setMDesc("");
    setMUom("Kg");
    setMTrack("STANDARD");
    setMRate(canPriceMaterial ? "10" : "0");
    setMWaste("3");
    setMTol("2");
    setMStatus("ACTIVE");

    setECode("");
    setEName("");
    setETrade("Mason");
    setEType("DIRECT_PERMANENT");
    setEBranchId(String(branches[0]?.branch_id || 1));
    setERate(canEditEmployeeRate ? "30" : "0");
    setEStatus("ACTIVE");

    setWCode("");
    setWName("");
    setWType("MAIN_YARD");
    setWBranchId(String(branches[0]?.branch_id || 1));
    setWStatus("ACTIVE");

    setBCode("");
    setBName("");
    setBStatus("ACTIVE");
    setDrawerOpen(true);
  }

  function openEditUser(u: any) {
    nextDrawerInstance();
    setEditRecord(u);
    setUName(u.full_name);
    setURole(u.role);
    setUActive(u.is_active);
    setUPass("");
    setDrawerOpen(true);
  }

  function openEditCustomer(c: any) {
    nextDrawerInstance();
    setEditRecord(c);
    setCCode(c.customer_code);
    setCName(c.legal_name);
    setCTrn(c.trn || "");
    setCTerms(c.billing_terms || "Net 30 Days");
    setCStatus(c.status || "ACTIVE");
    setDrawerOpen(true);
  }

  function openEditSupplier(s: any) {
    nextDrawerInstance();
    setEditRecord(s);
    setSCode(s.supplier_code);
    setSName(s.legal_name);
    setSSub(Boolean(s.is_subcontractor));
    setSTrnStatus(s.trn_status || "PENDING");
    setSTerms(s.payment_terms || "");
    setSApproval(s.approval_status || "PENDING_FINANCE");
    setDrawerOpen(true);
  }

  function openEditMaterial(m: any) {
    nextDrawerInstance();
    setEditRecord(m);
    setMCode(m.item_code);
    setMDesc(m.description);
    setMUom(m.base_uom);
    setMTrack(m.tracking_type || "STANDARD");
    setMRate(String(m.standard_rate ?? 0));
    setMWaste(String(m.wastage_norm_pct ?? 3));
    setMTol(String(m.tolerance_policy_pct ?? 2));
    setMStatus(m.status || "ACTIVE");
    setDrawerOpen(true);
  }

  function openEditEmployee(e: any) {
    nextDrawerInstance();
    setEditRecord(e);
    setECode(e.employee_code);
    setEName(e.full_name);
    setETrade(e.trade);
    setEType(e.employment_type || "DIRECT_PERMANENT");
    setEBranchId(String(e.branch_id || branches[0]?.branch_id || 1));
    setERate(String(e.hourly_cost_rate ?? 0));
    setEStatus(e.status || "ACTIVE");
    setDrawerOpen(true);
  }

  function openEditWarehouse(w: any) {
    nextDrawerInstance();
    setEditRecord(w);
    setWCode(w.warehouse_code);
    setWName(w.name);
    setWType(w.warehouse_type);
    setWStatus(w.status || "ACTIVE");
    setDrawerOpen(true);
  }

  function openEditBranch(b: any) {
    nextDrawerInstance();
    setEditRecord(b);
    setBCode(b.branch_code);
    setBName(b.name);
    setBStatus(b.status || "ACTIVE");
    setDrawerOpen(true);
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const instanceId = drawerInstanceRef.current;
    if (pendingInstanceId === instanceId) return;
    setPendingInstanceId(instanceId);
    const targetSubTab = subTab;
    const targetEdit = editRecord;
    try {
      if (targetSubTab === "users" && targetEdit) {
        await apiFetch(`/api/v1/org/users/${targetEdit.user_id}`, {
          method: "PATCH",
          body: JSON.stringify({
            full_name: uName,
            role: uRole,
            is_active: uActive,
            new_password: uPass || null,
          }),
        });
        notify(`Updated user ${targetEdit.email} (active tokens refreshed/revoked if changed).`);
      } else if (targetSubTab === "users") {
        await apiFetch("/api/v1/org/users", {
          method: "POST",
          body: JSON.stringify({
            email: uEmail,
            full_name: uName,
            password: uPass,
            role: uRole,
            branch_id: branches[0]?.branch_id || 1,
          }),
        });
        if (drawerInstanceRef.current === instanceId) {
          setUEmail("");
          setUName("");
          setUPass("");
          setURole("PROJECT_MANAGER");
        }
        notify("Created user record.");
      } else if (targetSubTab === "customers" && targetEdit) {
        await apiFetch(`/api/v1/org/customers/${targetEdit.customer_id}`, {
          method: "PATCH",
          body: JSON.stringify({
            legal_name: cName,
            trn: cTrn,
            billing_terms: cTerms,
            status: cStatus,
          }),
        });
        notify(`Updated client ${targetEdit.customer_code}.`);
      } else if (targetSubTab === "customers") {
        await apiFetch("/api/v1/org/customers", {
          method: "POST",
          body: JSON.stringify(
            canEditCustomer
              ? { customer_code: cCode, legal_name: cName, trn: cTrn || null, billing_terms: cTerms || null }
              : { customer_code: cCode, legal_name: cName }
          ),
        });
        if (drawerInstanceRef.current === instanceId) {
          setCCode("");
          setCName("");
          setCTrn("");
        }
        notify(
          canEditCustomer
            ? "Created customer record."
            : "Client created. Finance/Admin has been notified to complete TRN & billing terms."
        );
      } else if (targetSubTab === "suppliers" && targetEdit) {
        await apiFetch(`/api/v1/stage12/suppliers/${targetEdit.supplier_id}`, {
          method: "PATCH",
          body: JSON.stringify(
            canVerifySupplierFinance
              ? {
                  legal_name: sName,
                  is_subcontractor: sSub,
                  trn_status: sTrnStatus,
                  payment_terms: sTerms,
                  approval_status: sApproval,
                }
              : {
                  legal_name: sName,
                  is_subcontractor: sSub,
                  approval_status: sApproval,
                }
          ),
        });
        notify(`Updated supplier ${targetEdit.supplier_code}.`);
      } else if (targetSubTab === "suppliers") {
        await apiFetch("/api/v1/stage12/suppliers", {
          method: "POST",
          body: JSON.stringify(
            canVerifySupplierFinance
              ? {
                  supplier_code: sCode,
                  legal_name: sName,
                  is_subcontractor: sSub,
                  trn_status: sTrnStatus,
                  payment_terms: sTerms,
                }
              : { supplier_code: sCode, legal_name: sName, is_subcontractor: sSub }
          ),
        });
        if (drawerInstanceRef.current === instanceId) {
          setSCode("");
          setSName("");
        }
        notify(
          canVerifySupplierFinance
            ? "Created supplier record."
            : "Supplier onboarded. Finance/Admin notified to verify TRN status & payment terms."
        );
      } else if (targetSubTab === "materials" && targetEdit) {
        await apiFetch(`/api/v1/stage12/materials/${targetEdit.material_id}`, {
          method: "PATCH",
          body: JSON.stringify(
            canPriceMaterial
              ? {
                  description: mDesc,
                  base_uom: mUom,
                  tracking_type: mTrack,
                  standard_rate: Number(mRate),
                  wastage_norm_pct: Number(mWaste),
                  tolerance_policy_pct: Number(mTol),
                  status: mStatus,
                }
              : {
                  description: mDesc,
                  base_uom: mUom,
                  tracking_type: mTrack,
                  status: mStatus,
                }
          ),
        });
        notify(`Updated material ${targetEdit.item_code}.`);
      } else if (targetSubTab === "materials") {
        await apiFetch("/api/v1/stage12/materials", {
          method: "POST",
          body: JSON.stringify(
            canPriceMaterial
              ? {
                  item_code: mCode,
                  description: mDesc,
                  base_uom: mUom,
                  tracking_type: mTrack,
                  standard_rate: Number(mRate),
                  wastage_norm_pct: Number(mWaste),
                  tolerance_policy_pct: Number(mTol),
                }
              : { item_code: mCode, description: mDesc, base_uom: mUom, tracking_type: mTrack }
          ),
        });
        if (drawerInstanceRef.current === instanceId) {
          setMCode("");
          setMDesc("");
        }
        notify("Created material record.");
      } else if (targetSubTab === "employees" && targetEdit) {
        await apiFetch(`/api/v1/stage34/employees/${targetEdit.employee_id}`, {
          method: "PATCH",
          body: JSON.stringify(
            canEditEmployeeRate
              ? {
                  branch_id: Number(eBranchId || branches[0]?.branch_id || 1),
                  full_name: eName,
                  trade: eTrade,
                  employment_type: eType,
                  hourly_cost_rate: Number(eRate),
                  status: eStatus,
                }
              : {
                  branch_id: Number(eBranchId || branches[0]?.branch_id || 1),
                  full_name: eName,
                  trade: eTrade,
                  employment_type: eType,
                  status: eStatus,
                }
          ),
        });
        notify(`Updated employee ${targetEdit.employee_code}.`);
      } else if (targetSubTab === "employees") {
        await apiFetch("/api/v1/stage34/employees", {
          method: "POST",
          body: JSON.stringify(
            canEditEmployeeRate
              ? {
                  branch_id: Number(eBranchId || branches[0]?.branch_id || 1),
                  employee_code: eCode,
                  full_name: eName,
                  trade: eTrade,
                  employment_type: eType,
                  hourly_cost_rate: Number(eRate),
                }
              : {
                  branch_id: Number(eBranchId || branches[0]?.branch_id || 1),
                  employee_code: eCode,
                  full_name: eName,
                  trade: eTrade,
                  employment_type: eType,
                }
          ),
        });
        if (drawerInstanceRef.current === instanceId) {
          setECode("");
          setEName("");
        }
        notify(
          canEditEmployeeRate
            ? "Created employee record."
            : "Employee created. Finance & Admin have been notified to set the hourly cost rate."
        );
      } else if (targetSubTab === "warehouses" && targetEdit) {
        await apiFetch(`/api/v1/org/warehouses/${targetEdit.warehouse_id}`, {
          method: "PATCH",
          body: JSON.stringify({ name: wName, status: wStatus }),
        });
        notify(`Updated warehouse ${targetEdit.warehouse_code}.`);
      } else if (targetSubTab === "warehouses") {
        await apiFetch("/api/v1/org/warehouses", {
          method: "POST",
          body: JSON.stringify({
            branch_id: Number(wBranchId || branches[0]?.branch_id || 1),
            warehouse_code: wCode,
            name: wName,
            warehouse_type: wType,
          }),
        });
        if (drawerInstanceRef.current === instanceId) {
          setWCode("");
          setWName("");
        }
        notify("Created warehouse & default storage bin.");
      } else if (targetSubTab === "branches" && targetEdit) {
        await apiFetch(`/api/v1/org/branches/${targetEdit.branch_id}`, {
          method: "PATCH",
          body: JSON.stringify({ name: bName, status: bStatus }),
        });
        notify(`Updated branch ${targetEdit.branch_code}.`);
      } else if (targetSubTab === "branches") {
        await apiFetch("/api/v1/org/branches", {
          method: "POST",
          body: JSON.stringify({ branch_code: bCode, name: bName }),
        });
        if (drawerInstanceRef.current === instanceId) {
          setBCode("");
          setBName("");
        }
        notify("Created branch record.");
      }

      if (drawerInstanceRef.current === instanceId) {
        setEditRecord(null);
        setDrawerOpen(false);
      }
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    } finally {
      setPendingInstanceId((cur) => (cur === instanceId ? null : cur));
    }
  }

  const pendingRateWorkers = employees.filter((e: any) => e.status !== "INACTIVE" && Number(e.hourly_cost_rate || 0) <= 0);

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5 bg-[#EDE8DF] p-1 rounded-xl">
          {(
            [
              ["users", `Staff IDs (${users.length})`],
              ["customers", `Clients (${customers.length})`],
              ["suppliers", `Suppliers (${suppliers.length})`],
              ["materials", `Materials (${materials.length})`],
              ["employees", `Workforce (${employees.length})`],
              ["warehouses", `Warehouses (${warehouses.length})`],
              ["branches", `Branches (${branches.length})`],
            ] as [MasterSubTab, string][]
          ).map(([k, lbl]) => (
            <button
              key={k}
              onClick={() => {
                nextDrawerInstance();
                setEditRecord(null);
                setDrawerOpen(false);
                setSubTab(k);
              }}
              className={`px-3 py-1.5 rounded-lg text-xs font-semibold transition ${
                subTab === k ? "bg-white text-[#171A1F] shadow-sm" : "text-[#5D6470] hover:text-[#171A1F]"
              }`}
            >
              {lbl}
            </button>
          ))}
        </div>
        {canAddForTab(subTab) ? (
          <button onClick={openAddDrawer} className="btn-copper">
            <Plus className="w-3.5 h-3.5" /> Add {SINGULAR_LABEL[subTab]}
          </button>
        ) : (
          <button
            type="button"
            onClick={() =>
              triggerRbacDenied(
                `Adding a new ${SINGULAR_LABEL[subTab]} is restricted for your role (${role}).`,
                AUTHORIZED_CREATE[subTab]
              )
            }
            className="btn-secondary opacity-75"
          >
            <Lock className="w-3.5 h-3.5 text-[#B42318]" /> Add {SINGULAR_LABEL[subTab]}
          </button>
        )}
      </div>

      {subTab === "employees" && pendingRateWorkers.length > 0 && (
        <div className="p-3.5 rounded-xl bg-[#FDF3E3] border border-[#F5DCB2] text-[#7A4409] flex items-center gap-2.5 text-xs">
          <AlertTriangle className="w-4 h-4 text-[#C26D2D] shrink-0" />
          <span>
            <strong>{pendingRateWorkers.length} worker(s) pending hourly cost rate setup</strong> (AED 0.00).{" "}
            {canEditEmployeeRate
              ? "Click Set Rate on any pending row to assign the authorized hourly cost rate."
              : "Finance & Admin have been notified to assign authorized hourly cost rates."}
          </span>
        </div>
      )}

      <SectionCard
        title={subTab.toUpperCase()}
        subtitle="Strict decision-scoped master governance — actions limited to authorized roles"
      >
        <div className="overflow-x-auto">
          {subTab === "users" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Name</th>
                  <th className="py-2 px-3">Email</th>
                  <th className="py-2 px-3">Role</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {users.map((u: any) => (
                  <tr key={u.user_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-medium">{u.full_name}</td>
                    <td className="py-2.5 px-3 font-mono text-xs">{u.email}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={u.role} /></td>
                    <td className="py-2.5 px-3"><StatusBadge status={u.is_active ? "ACTIVE" : "INACTIVE"} /></td>
                    <td className="py-2.5 px-3">
                      {isUserAdmin ? (
                        <button onClick={() => openEditUser(u)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Staff IDs" authorizedRoles={AUTHORIZED_EDIT.users} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {subTab === "customers" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Client Legal Name</th>
                  <th className="py-2 px-3">TRN</th>
                  <th className="py-2 px-3">Billing Terms</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {customers.map((c: any) => (
                  <tr key={c.customer_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">{c.customer_code}</td>
                    <td className="py-2.5 px-3 font-medium">{c.legal_name}</td>
                    <td className="py-2.5 px-3 font-mono text-xs">
                      {c.trn ? c.trn : <StatusBadge status="PENDING_FINANCE" />}
                    </td>
                    <td className="py-2.5 px-3 text-xs">{c.billing_terms || "—"}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={c.status || "ACTIVE"} /></td>
                    <td className="py-2.5 px-3">
                      {canEditCustomer ? (
                        <button onClick={() => openEditCustomer(c)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Client TRN & billing terms" authorizedRoles={AUTHORIZED_EDIT.customers} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {subTab === "suppliers" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Supplier Name</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3">TRN Verification</th>
                  <th className="py-2 px-3">Payment Terms</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {suppliers.map((s: any) => (
                  <tr key={s.supplier_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">{s.supplier_code}</td>
                    <td className="py-2.5 px-3 font-medium">{s.legal_name}</td>
                    <td className="py-2.5 px-3 text-xs">{s.is_subcontractor ? "Subcontractor" : "Material Vendor"}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={s.trn_status || "PENDING"} /></td>
                    <td className="py-2.5 px-3 text-xs">{s.payment_terms || "—"}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={s.approval_status} /></td>
                    <td className="py-2.5 px-3">
                      {canManageSupplier ? (
                        <button onClick={() => openEditSupplier(s)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Suppliers" authorizedRoles={AUTHORIZED_EDIT.suppliers} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {subTab === "materials" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Description</th>
                  <th className="py-2 px-3">UOM</th>
                  <th className="py-2 px-3 text-right">Std Rate</th>
                  <th className="py-2 px-3">Wastage / Tol %</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {materials.map((m: any) => (
                  <tr key={m.material_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">{m.item_code}</td>
                    <td className="py-2.5 px-3 font-medium">{m.description}</td>
                    <td className="py-2.5 px-3">{m.base_uom}</td>
                    <td className="py-2.5 px-3 text-right tabular-nums">
                      {Number(m.standard_rate || 0) > 0 ? fmtAED(m.standard_rate) : <StatusBadge status="RATE_PENDING" />}
                    </td>
                    <td className="py-2.5 px-3 tabular-nums text-xs">
                      {m.wastage_norm_pct}% / {m.tolerance_policy_pct}%
                    </td>
                    <td className="py-2.5 px-3"><StatusBadge status={m.status || "ACTIVE"} /></td>
                    <td className="py-2.5 px-3">
                      {canManageMaterial ? (
                        <button onClick={() => openEditMaterial(m)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Materials" authorizedRoles={AUTHORIZED_EDIT.materials} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {subTab === "employees" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Name</th>
                  <th className="py-2 px-3">Trade</th>
                  <th className="py-2 px-3 text-right">Hourly Rate</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {employees.map((e: any) => {
                  const ratePending = Number(e.hourly_cost_rate || 0) <= 0;
                  return (
                    <tr key={e.employee_id} className="border-b border-[#EFEAE0] last:border-0">
                      <td className="py-2.5 px-3 font-mono text-xs">{e.employee_code}</td>
                      <td className="py-2.5 px-3 font-medium">{e.full_name}</td>
                      <td className="py-2.5 px-3">{e.trade}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">
                        {ratePending ? <StatusBadge status="RATE_PENDING" /> : fmtAED(e.hourly_cost_rate)}
                      </td>
                      <td className="py-2.5 px-3"><StatusBadge status={e.status || "ACTIVE"} /></td>
                      <td className="py-2.5 px-3">
                        {canManageEmployee ? (
                          <button
                            onClick={() => openEditEmployee(e)}
                            className={ratePending && canEditEmployeeRate ? "btn-copper py-1 px-2.5 text-xs" : "btn-secondary py-1 px-2.5 text-xs"}
                          >
                            <UserCog className="w-3.5 h-3.5" /> {ratePending && canEditEmployeeRate ? "Set Rate" : "Manage"}
                          </button>
                        ) : (
                          <RestrictedManageButton label="Workforce" authorizedRoles={AUTHORIZED_EDIT.employees} />
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          )}
          {subTab === "warehouses" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Warehouse Name</th>
                  <th className="py-2 px-3">Type</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {warehouses.map((w: any) => (
                  <tr key={w.warehouse_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">{w.warehouse_code}</td>
                    <td className="py-2.5 px-3 font-medium">{w.name}</td>
                    <td className="py-2.5 px-3 text-xs">{w.warehouse_type}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={w.status} /></td>
                    <td className="py-2.5 px-3">
                      {canManageWarehouse ? (
                        <button onClick={() => openEditWarehouse(w)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Warehouses" authorizedRoles={AUTHORIZED_EDIT.warehouses} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {subTab === "branches" && (
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-xs uppercase text-[#5D6470] border-b border-[#E4DED3]">
                <tr>
                  <th className="py-2 px-3">Code</th>
                  <th className="py-2 px-3">Branch Name</th>
                  <th className="py-2 px-3">Status</th>
                  <th className="py-2 px-3">Manage</th>
                </tr>
              </thead>
              <tbody>
                {branches.map((b: any) => (
                  <tr key={b.branch_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">{b.branch_code}</td>
                    <td className="py-2.5 px-3 font-medium">{b.name}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={b.status || "ACTIVE"} /></td>
                    <td className="py-2.5 px-3">
                      {canManageBranch ? (
                        <button onClick={() => openEditBranch(b)} className="btn-secondary py-1 px-2.5 text-xs">
                          <UserCog className="w-3.5 h-3.5" /> Manage
                        </button>
                      ) : (
                        <RestrictedManageButton label="Branches" authorizedRoles={AUTHORIZED_EDIT.branches} />
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </SectionCard>

      <Drawer
        open={drawerOpen}
        onClose={() => {
          nextDrawerInstance();
          setEditRecord(null);
          setDrawerOpen(false);
        }}
        title={editRecord ? `Manage ${SINGULAR_LABEL[subTab]}` : `Add ${SINGULAR_LABEL[subTab]}`}
      >
        <form onSubmit={handleSubmit} className="space-y-4">
          {subTab === "users" && (
            <>
              {!editRecord && (
                <input required type="email" value={uEmail} onChange={(e) => setUEmail(e.target.value)} placeholder="Staff Email" className="input-field" />
              )}
              <input required value={uName} onChange={(e) => setUName(e.target.value)} placeholder="Full Name" className="input-field" />
              <input
                type="password"
                required={!editRecord}
                value={uPass}
                onChange={(e) => setUPass(e.target.value)}
                placeholder={editRecord ? "Reset Password (leave blank to keep)" : "Initial Password (8+ chars, mixed)"}
                className="input-field"
              />
              <select value={uRole} onChange={(e) => setURole(e.target.value)} className="input-field">
                {ROLE_OPTIONS.map((r) => (
                  <option key={r} value={r}>{r}</option>
                ))}
              </select>
              {editRecord && (
                <label className="flex items-center gap-2 text-sm">
                  <input type="checkbox" checked={uActive} onChange={(e) => setUActive(e.target.checked)} className="accent-[#C26D2D]" />
                  <span>Account Active (uncheck to lock out immediately)</span>
                </label>
              )}
            </>
          )}
          {subTab === "customers" && (
            <>
              {!editRecord && (
                <input required value={cCode} onChange={(e) => setCCode(e.target.value)} placeholder="Customer Code (CUST-002)" className="input-field font-mono" />
              )}
              <input required value={cName} onChange={(e) => setCName(e.target.value)} placeholder="Client Legal Name" className="input-field" />
              {canEditCustomer ? (
                <>
                  <input value={cTrn} onChange={(e) => setCTrn(e.target.value)} placeholder="UAE TRN (15 digits)" className="input-field font-mono" />
                  <input value={cTerms} onChange={(e) => setCTerms(e.target.value)} placeholder="Billing Terms (e.g. 30 Days from IPC Certification)" className="input-field" />
                  {editRecord && (
                    <select value={cStatus} onChange={(e) => setCStatus(e.target.value)} className="input-field">
                      <option value="ACTIVE">ACTIVE</option>
                      <option value="INACTIVE">INACTIVE</option>
                    </select>
                  )}
                </>
              ) : (
                <LockedFieldNotice
                  text="TRN and Billing Terms are Finance/Admin controlled. Finance will be notified to complete setup after saving."
                  authorizedRoles="FINANCE, ADMIN"
                />
              )}
            </>
          )}
          {subTab === "suppliers" && (
            <>
              {!editRecord && (
                <input required value={sCode} onChange={(e) => setSCode(e.target.value)} placeholder="Supplier Code" className="input-field font-mono" />
              )}
              <input required value={sName} onChange={(e) => setSName(e.target.value)} placeholder="Supplier Legal Name" className="input-field" />
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={sSub} onChange={(e) => setSSub(e.target.checked)} className="accent-[#C26D2D]" />
                <span>Is Subcontractor</span>
              </label>
              {canVerifySupplierFinance ? (
                <>
                  <div>
                    <label className="block text-xs font-semibold text-[#5D6470] mb-1">TRN Verification Status (Finance/Admin)</label>
                    <select value={sTrnStatus} onChange={(e) => setSTrnStatus(e.target.value)} className="input-field">
                      <option value="PENDING">PENDING</option>
                      <option value="VERIFIED">VERIFIED</option>
                      <option value="REJECTED">REJECTED</option>
                    </select>
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-[#5D6470] mb-1">Payment Terms (Finance/Admin)</label>
                    <input value={sTerms} onChange={(e) => setSTerms(e.target.value)} placeholder="e.g. Net 30 Days" className="input-field" />
                  </div>
                  {editRecord && (
                    <div>
                      <label className="block text-xs font-semibold text-[#5D6470] mb-1">Supplier Status</label>
                      <select value={sApproval} onChange={(e) => setSApproval(e.target.value)} className="input-field">
                        <option value="APPROVED">APPROVED</option>
                        <option value="PENDING_FINANCE">PENDING_FINANCE</option>
                        <option value="INACTIVE">INACTIVE</option>
                      </select>
                    </div>
                  )}
                </>
              ) : (
                <>
                  <LockedFieldNotice
                    text={`TRN verification status (${sTrnStatus}) and payment terms (${sTerms || "Pending Finance Review"}) are owned by Finance & Admin.`}
                    authorizedRoles="FINANCE, ADMIN"
                  />
                  {editRecord && (
                    <div>
                      <label className="block text-xs font-semibold text-[#5D6470] mb-1">Supplier Operational Status</label>
                      <select value={sApproval} onChange={(e) => setSApproval(e.target.value)} className="input-field">
                        {sTrnStatus === "VERIFIED" && <option value="APPROVED">APPROVED</option>}
                        <option value="PENDING_FINANCE">PENDING_FINANCE</option>
                        <option value="INACTIVE">INACTIVE</option>
                      </select>
                    </div>
                  )}
                </>
              )}
            </>
          )}
          {subTab === "materials" && (
            <>
              {!editRecord && (
                <input required value={mCode} onChange={(e) => setMCode(e.target.value)} placeholder="Item Code (MAT-...)" className="input-field font-mono" />
              )}
              <input required value={mDesc} onChange={(e) => setMDesc(e.target.value)} placeholder="Material Description" className="input-field" />
              <div className="grid grid-cols-2 gap-3">
                <input required value={mUom} onChange={(e) => setMUom(e.target.value)} placeholder="Base UOM (Kg, m3, Nos)" className="input-field" />
                <select value={mTrack} onChange={(e) => setMTrack(e.target.value)} className="input-field">
                  <option value="STANDARD">STANDARD</option>
                  <option value="BATCH">BATCH</option>
                  <option value="SERIAL">SERIAL</option>
                </select>
              </div>
              {canPriceMaterial ? (
                <div className="grid grid-cols-3 gap-3">
                  <div>
                    <label className="block text-xs font-semibold text-[#5D6470] mb-1">Std Rate AED</label>
                    <input type="number" min="0" step="any" value={mRate} onChange={(e) => setMRate(e.target.value)} className="input-field tabular-nums" />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-[#5D6470] mb-1">Wastage %</label>
                    <input type="number" min="0" step="any" value={mWaste} onChange={(e) => setMWaste(e.target.value)} className="input-field tabular-nums" />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold text-[#5D6470] mb-1">Tolerance %</label>
                    <input type="number" min="0" step="any" value={mTol} onChange={(e) => setMTol(e.target.value)} className="input-field tabular-nums" />
                  </div>
                </div>
              ) : (
                <LockedFieldNotice
                  text="Standard rate, wastage norm %, and tolerance % are controlled by Estimator/QS, Finance, or Admin."
                  authorizedRoles="ESTIMATOR_QS, FINANCE, ADMIN"
                />
              )}
              {editRecord && (
                <select value={mStatus} onChange={(e) => setMStatus(e.target.value)} className="input-field">
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="INACTIVE">INACTIVE</option>
                </select>
              )}
            </>
          )}
          {subTab === "employees" && (
            <>
              {!editRecord && (
                <input required value={eCode} onChange={(e) => setECode(e.target.value)} placeholder="Employee Code" className="input-field font-mono" />
              )}
              <input required value={eName} onChange={(e) => setEName(e.target.value)} placeholder="Full Name" className="input-field" />
              <div className="grid grid-cols-2 gap-3">
                <input required value={eTrade} onChange={(e) => setETrade(e.target.value)} placeholder="Trade (Mason, Steel Fixer)" className="input-field" />
                <select value={eType} onChange={(e) => setEType(e.target.value)} className="input-field">
                  <option value="DIRECT_PERMANENT">DIRECT_PERMANENT</option>
                  <option value="DIRECT_CONTRACT">DIRECT_CONTRACT</option>
                </select>
              </div>
              {branches.length > 0 && (
                <select value={eBranchId || String(branches[0]?.branch_id || 1)} onChange={(e) => setEBranchId(e.target.value)} className="input-field">
                  {branches.map((b: any) => (
                    <option key={b.branch_id} value={b.branch_id}>{b.branch_code} - {b.name}</option>
                  ))}
                </select>
              )}
              {canEditEmployeeRate ? (
                <div>
                  <label className="block text-xs font-semibold text-[#5D6470] mb-1">Hourly Cost Rate (AED) — Admin / Finance Only</label>
                  <input required type="number" min="0" step="any" value={eRate} onChange={(e) => setERate(e.target.value)} placeholder="Hourly Rate AED" className="input-field tabular-nums" />
                </div>
              ) : (
                <LockedFieldNotice
                  tone="amber"
                  text={`Hourly Cost Rate (${editRecord ? fmtAED(editRecord.hourly_cost_rate) : "AED 0.00"}) can only be set or edited by Finance or Admin. Finance & Admin will be notified automatically.`}
                  authorizedRoles="FINANCE, ADMIN"
                />
              )}
              {editRecord && (
                <select value={eStatus} onChange={(e) => setEStatus(e.target.value)} className="input-field">
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="INACTIVE">INACTIVE</option>
                </select>
              )}
            </>
          )}
          {subTab === "warehouses" && (
            <>
              {!editRecord && (
                <>
                  <input required value={wCode} onChange={(e) => setWCode(e.target.value)} placeholder="Warehouse Code (WH-...)" className="input-field font-mono" />
                  <select value={wType} onChange={(e) => setWType(e.target.value)} className="input-field">
                    <option value="MAIN_YARD">MAIN_YARD</option>
                    <option value="SITE_STORE">SITE_STORE</option>
                    <option value="QUARANTINE">QUARANTINE</option>
                  </select>
                  {branches.length > 0 && (
                    <select value={wBranchId || String(branches[0]?.branch_id || 1)} onChange={(e) => setWBranchId(e.target.value)} className="input-field">
                      {branches.map((b: any) => (
                        <option key={b.branch_id} value={b.branch_id}>{b.branch_code} - {b.name}</option>
                      ))}
                    </select>
                  )}
                </>
              )}
              <input required value={wName} onChange={(e) => setWName(e.target.value)} placeholder="Warehouse Name" className="input-field" />
              {editRecord && (
                <select value={wStatus} onChange={(e) => setWStatus(e.target.value)} className="input-field">
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="INACTIVE">INACTIVE</option>
                </select>
              )}
            </>
          )}
          {subTab === "branches" && (
            <>
              {!editRecord && (
                <input required value={bCode} onChange={(e) => setBCode(e.target.value)} placeholder="Branch Code (BR-...)" className="input-field font-mono" />
              )}
              <input required value={bName} onChange={(e) => setBName(e.target.value)} placeholder="Branch Name" className="input-field" />
              {editRecord && (
                <select value={bStatus} onChange={(e) => setBStatus(e.target.value)} className="input-field">
                  <option value="ACTIVE">ACTIVE</option>
                  <option value="INACTIVE">INACTIVE</option>
                </select>
              )}
            </>
          )}
          <button disabled={isSubmitting} className="btn-copper w-full py-2.5 disabled:opacity-50">
            {isSubmitting ? "Saving..." : "Save Record"}
          </button>
        </form>
      </Drawer>
    </div>
  );
}
