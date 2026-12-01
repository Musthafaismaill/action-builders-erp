"use client";

import React, { useEffect, useRef, useState } from "react";
import { Plus, Trash2, Users } from "lucide-react";
import { apiFetch, fmtAED, getStoredUser, getToken, PaginatedResponse, SessionUser, unwrapList } from "@/lib/api";
import { Drawer, EmptyState, SectionCard, StatTile, StatusBadge } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
interface Stage12Props {
  currentUser: SessionUser;
  selectedProjectId: number | null;
  projects: any[];
  sites: any[];
  customers: any[];
  branches: any[];
  users?: any[];
  materials: any[];
  suppliers: any[];
  boqs: any[];
  activities: any[];
  requirements: any[];
  prs: any[];
  quotes: any[];
  lpos: any[];
  onRefresh: () => void;
  notify: (msg: string, isErr?: boolean) => void;
}

function canOverrideSoD(user: SessionUser): boolean {
  return user.role === "ADMIN" || user.role === "MANAGEMENT_APPROVER";
}

function createInitialBoqLines() {
  return [
    {
      item_no: "1.1",
      cost_type: "MATERIAL",
      material_id: "",
      activity_id: "",
      description: "",
      quantity: 1,
      uom: "Kg",
      rate: 0,
      sell_rate: 0,
      wastage_pct: 0,
      cost_code: "CC-MAT",
    },
  ];
}

export function Stage1Baseline({
  currentUser,
  selectedProjectId,
  projects,
  sites,
  customers,
  branches,
  users = [],
  materials,
  boqs,
  activities,
  onRefresh,
  notify,
}: Stage12Props) {
  const [drawer, setDrawer] = useState<null | "project" | "site" | "activity" | "boq" | "revise" | "members">(null);
  const [reviseTarget, setReviseTarget] = useState<any>(null);
  const [memberProject, setMemberProject] = useState<any>(null);
  const [members, setMembers] = useState<any[]>([]);
  const [membersLoading, setMembersLoading] = useState(false);
  const [membersMutating, setMembersMutating] = useState(false);
  const [membersReadyProjectId, setMembersReadyProjectId] = useState<number | null>(null);
  const [membersStale, setMembersStale] = useState(false);
  const [membersReloadError, setMembersReloadError] = useState<string | null>(null);
  const activeMemberProjIdRef = useRef<number | null>(null);
  const memberReqSeqRef = useRef(0);
  const drawerGenRef = useRef(0);
  const mountedRef = useRef(true);

  function openDrawer(next: Exclude<typeof drawer, null>) {
    drawerGenRef.current += 1;
    setDrawer(next);
  }

  function closeDrawer() {
    drawerGenRef.current += 1;
    setDrawer(null);
  }

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  function isCurrentAccountSessionActive(): boolean {
    const tok = getToken();
    const stored = getStoredUser();
    return Boolean(tok && stored && stored.user_id === currentUser.user_id);
  }

  function isCurrentAccountActive(): boolean {
    return mountedRef.current && isCurrentAccountSessionActive();
  }

  function completeCurrentAccountWrite(applyLocalUpdates: () => void): void {
    if (!isCurrentAccountSessionActive()) return;
    if (mountedRef.current) {
      applyLocalUpdates();
    }
    onRefresh();
  }

  function completeDrawerWrite(submitGen: number, successMsg: string, clearDraft: () => void): void {
    completeCurrentAccountWrite(() => {
      notify(successMsg);
      if (drawerGenRef.current === submitGen) {
        clearDraft();
        closeDrawer();
      }
    });
  }

  function requireCurrentAccount(): boolean {
    if (!mountedRef.current) return false;
    if (!isCurrentAccountSessionActive()) {
      notify("Signed-in account changed. Reloading workspace for the current account.", true);
      return false;
    }
    return true;
  }
  const [addMemberUserId, setAddMemberUserId] = useState<string>("");
  const [addMemberRole, setAddMemberRole] = useState("SITE_ENGINEER");

  const defaultPid = selectedProjectId || projects[0]?.project_id || "";
  const [pCode, setPCode] = useState("");
  const [pName, setPName] = useState("");
  const [custId, setCustId] = useState<string>("");
  const [branchId, setBranchId] = useState<string>("");
  const [contractVal, setContractVal] = useState("1500000");

  const [siteProjId, setSiteProjId] = useState<string>("");
  const [siteCode, setSiteCode] = useState("");
  const [siteName, setSiteName] = useState("");
  const [siteAddr, setSiteAddr] = useState("");

  const [actProjId, setActProjId] = useState<string>("");
  const [actCode, setActCode] = useState("WBS-1.3");
  const [actName, setActName] = useState("Superstructure Concrete");
  const [actStart, setActStart] = useState("");
  const [actEnd, setActEnd] = useState("");
  const [actDep, setActDep] = useState("");

  const [boqProjId, setBoqProjId] = useState<string>("");
  const [createBoqTitle, setCreateBoqTitle] = useState("");
  const [createBoqLines, setCreateBoqLines] = useState<any[]>(() => createInitialBoqLines());
  const [reviseBoqTitle, setReviseBoqTitle] = useState("");
  const [reviseBoqLines, setReviseBoqLines] = useState<any[]>([]);

  const isApprover = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER"].includes(currentUser.role);
  const canCreateProject = ["ADMIN", "PROJECT_MANAGER"].includes(currentUser.role);
  const canManageMembers = canCreateProject;
  const canCreateWbsBoq = ["ADMIN", "PROJECT_MANAGER", "ESTIMATOR_QS"].includes(currentUser.role);
  const canAddSite = ["ADMIN", "PROJECT_MANAGER", "SITE_ENGINEER"].includes(currentUser.role);

  const activeCustomers = customers.filter((c) => c.status !== "INACTIVE");
  const activeBranches = branches.filter((b) => b.status !== "INACTIVE");
  const activeMaterials = materials.filter((m) => m.status !== "INACTIVE");

  const isReviseMode = drawer === "revise" && Boolean(reviseTarget);
  const boqTitle = isReviseMode ? reviseBoqTitle : createBoqTitle;
  const setBoqTitle = isReviseMode ? setReviseBoqTitle : setCreateBoqTitle;
  const boqLines = isReviseMode ? reviseBoqLines : createBoqLines;
  const setBoqLines = isReviseMode ? setReviseBoqLines : setCreateBoqLines;

  const effActProjId = Number(actProjId || defaultPid || 0);
  const actProjectActivities = activities.filter((a) => a.project_id === effActProjId);

  const effBoqProjId = isReviseMode && reviseTarget ? Number(reviseTarget.project_id) : Number(boqProjId || defaultPid || 0);
  const boqProjectActivities = activities.filter((a) => a.project_id === effBoqProjId);

  function addBoqLine() {
    setBoqLines((prev) => {
      const used = new Set(prev.map((l) => String(l.item_no || "").trim()));
      let seq = 1;
      while (used.has(`1.${seq}`)) seq += 1;
      return [
        ...prev,
        {
          item_no: `1.${seq}`,
          cost_type: "LABOUR",
          material_id: "",
          activity_id: "",
          description: "Site Crew Execution",
          quantity: 100,
          uom: "Hrs",
          rate: 35,
          sell_rate: 52,
          wastage_pct: 0,
          cost_code: "CC-LAB",
        },
      ];
    });
  }

  function updateLine(idx: number, key: string, val: any) {
    setBoqLines((prev) =>
      prev.map((l, i) => {
        if (i !== idx) return l;
        const next = { ...l, [key]: val };
        if (key === "cost_type" && val !== "MATERIAL") {
          next.material_id = "";
        }
        return next;
      })
    );
  }

  function openNewBoq() {
    setReviseTarget(null);
    setBoqProjId("");
    setCreateBoqTitle("");
    setCreateBoqLines(createInitialBoqLines());
    openDrawer("boq");
  }

  function openRevise(b: any) {
    setReviseTarget(b);
    setReviseBoqTitle(b.title);
    setReviseBoqLines(
      (b.items || []).map((i: any) => ({
        item_no: i.item_no,
        cost_type: i.cost_type,
        material_id: i.material_id ? String(i.material_id) : "",
        activity_id: i.activity_id ? String(i.activity_id) : "",
        description: i.description,
        quantity: Number(i.quantity),
        uom: i.uom,
        rate: Number(i.rate),
        sell_rate: Number(i.sell_rate),
        wastage_pct: Number(i.wastage_pct),
        cost_code: i.cost_code || "CC-MAT",
      }))
    );
    openDrawer("revise");
  }

  async function loadProjectMembers(projId: number) {
    const reqId = ++memberReqSeqRef.current;
    setMembersLoading(true);
    setMembersStale(false);
    setMembersReloadError(null);
    try {
      const listRes = await apiFetch<any[] | PaginatedResponse<any>>(`/api/v1/org/projects/${projId}/members?limit=200`);
      const list = unwrapList(listRes);
      if (activeMemberProjIdRef.current !== projId || reqId !== memberReqSeqRef.current) return;
      setMembers(list);
      setMembersReadyProjectId(projId);
      setMembersStale(false);
      setMembersReloadError(null);
    } catch (err: any) {
      if (activeMemberProjIdRef.current !== projId || reqId !== memberReqSeqRef.current) return;
      setMembersStale(true);
      setMembersReloadError(err.message);
      notify(`Failed to load project members: ${err.message}`, true);
    } finally {
      if (activeMemberProjIdRef.current === projId && reqId === memberReqSeqRef.current) {
        setMembersLoading(false);
      }
    }
  }

  async function openMembers(proj: any) {
    activeMemberProjIdRef.current = proj.project_id;
    setMemberProject(proj);
    setMembers([]);
    setMembersReadyProjectId(null);
    setMembersStale(false);
    setMembersReloadError(null);
    openDrawer("members");
    if (!addMemberUserId && users.length) {
      setAddMemberUserId(String(users[0].user_id));
      setAddMemberRole(users[0].role || "SITE_ENGINEER");
    }
    await loadProjectMembers(proj.project_id);
  }

  async function mutateAndReloadMembers(targetProjId: number, mutateFn: () => Promise<unknown>, successMsg: string) {
    if (!requireCurrentAccount()) return;
    setMembersMutating(true);
    try {
      await mutateFn();
    } catch (err: any) {
      if (!isCurrentAccountActive()) return;
      setMembersMutating(false);
      notify(err.message, true);
      return;
    }
    if (!isCurrentAccountActive()) return;
    setMembersMutating(false);
    notify(successMsg);
    if (activeMemberProjIdRef.current !== targetProjId) return;
    const reqId = ++memberReqSeqRef.current;
    setMembersLoading(true);
    try {
      const listRes = await apiFetch<any[] | PaginatedResponse<any>>(`/api/v1/org/projects/${targetProjId}/members?limit=200`);
      const list = unwrapList(listRes);
      if (!isCurrentAccountActive() || activeMemberProjIdRef.current !== targetProjId || reqId !== memberReqSeqRef.current) return;
      setMembers(list);
      setMembersReadyProjectId(targetProjId);
      setMembersStale(false);
      setMembersReloadError(null);
    } catch (err: any) {
      if (!isCurrentAccountActive() || activeMemberProjIdRef.current !== targetProjId || reqId !== memberReqSeqRef.current) return;
      setMembersStale(true);
      setMembersReloadError(err.message);
    } finally {
      if (isCurrentAccountActive() && activeMemberProjIdRef.current === targetProjId && reqId === memberReqSeqRef.current) {
        setMembersLoading(false);
      }
    }
  }

  async function addProjectMember(e: React.FormEvent) {
    e.preventDefault();
    if (!memberProject || membersReadyProjectId !== memberProject.project_id) return;
    const uid = Number(addMemberUserId || users[0]?.user_id);
    if (!uid) return notify("Select a staff member", true);
    const targetProjId = memberProject.project_id;
    await mutateAndReloadMembers(
      targetProjId,
      () =>
        apiFetch(`/api/v1/org/projects/${targetProjId}/members`, {
          method: "POST",
          body: JSON.stringify({ user_id: uid, project_role: addMemberRole }),
        }),
      "Staff assigned to project."
    );
  }

  async function removeProjectMember(userId: number) {
    if (!memberProject || membersReadyProjectId !== memberProject.project_id) return;
    const targetProjId = memberProject.project_id;
    await mutateAndReloadMembers(
      targetProjId,
      () => apiFetch(`/api/v1/org/projects/${targetProjId}/members/${userId}`, { method: "DELETE" }),
      "Project member removed."
    );
  }

  async function submitProject(e: React.FormEvent) {
    e.preventDefault();
    if (!requireCurrentAccount()) return;
    const submitGen = drawerGenRef.current;
    const cid = Number(custId || activeCustomers[0]?.customer_id);
    const bid = Number(branchId || activeBranches[0]?.branch_id);
    if (!cid) return notify("Add an active Client (Customer) in Users & Masters first.", true);
    try {
      await apiFetch("/api/v1/org/projects", {
        method: "POST",
        body: JSON.stringify({
          customer_id: cid,
          branch_id: bid,
          project_code: pCode,
          project_name: pName,
          contract_value: Number(contractVal),
          retention_pct: 10,
          advance_pct: 10,
        }),
      });
      completeDrawerWrite(submitGen, "Project registered with dedicated Site Store & Storage Locations.", () => {
        setPCode("");
        setPName("");
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  async function submitSite(e: React.FormEvent) {
    e.preventDefault();
    if (!requireCurrentAccount()) return;
    const submitGen = drawerGenRef.current;
    const pid = Number(siteProjId || defaultPid);
    if (!pid) return notify("Create a Project first.", true);
    try {
      await apiFetch("/api/v1/org/sites", {
        method: "POST",
        body: JSON.stringify({ project_id: pid, site_code: siteCode, name: siteName, address: siteAddr || null }),
      });
      completeDrawerWrite(submitGen, "Construction site registered.", () => {
        setSiteCode("");
        setSiteName("");
        setSiteAddr("");
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  async function submitActivity(e: React.FormEvent) {
    e.preventDefault();
    if (!requireCurrentAccount()) return;
    const submitGen = drawerGenRef.current;
    const pid = effActProjId;
    if (!pid) return notify("Create a Project first.", true);
    if (actDep && !actProjectActivities.some((a) => a.activity_id === Number(actDep))) {
      return notify("Selected predecessor activity does not belong to the active project.", true);
    }
    try {
      await apiFetch("/api/v1/stage12/activities", {
        method: "POST",
        body: JSON.stringify({
          project_id: pid,
          activity_code: actCode,
          name: actName,
          start_date: actStart || null,
          end_date: actEnd || null,
          depends_on_activity_id: actDep ? Number(actDep) : null,
        }),
      });
      completeDrawerWrite(submitGen, "WBS activity added to schedule.", () => {
        setActDep("");
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  async function submitBoq(e: React.FormEvent) {
    e.preventDefault();
    if (!requireCurrentAccount()) return;
    const submitGen = drawerGenRef.current;
    const submitIsRevise = drawer === "revise" && Boolean(reviseTarget);
    const submitReviseTarget = reviseTarget;
    const submitTitle = boqTitle;
    const submitLines = boqLines;
    const pid = effBoqProjId;
    if (!pid && !submitIsRevise) return notify("Create a Project first.", true);
    const validActIds = new Set(boqProjectActivities.map((a) => Number(a.activity_id)));
    if (submitLines.some((l) => l.activity_id && !validActIds.has(Number(l.activity_id)))) {
      return notify("One or more BOQ lines reference a WBS activity from another project.", true);
    }
    try {
      const cleanItems = submitLines.map((l) => ({
        item_no: l.item_no,
        cost_type: l.cost_type,
        material_id: l.cost_type === "MATERIAL" && l.material_id ? Number(l.material_id) : null,
        activity_id: l.activity_id ? Number(l.activity_id) : null,
        description: l.description,
        quantity: Number(l.quantity),
        uom: l.uom,
        rate: Number(l.rate),
        sell_rate: Number(l.sell_rate),
        wastage_pct: Number(l.wastage_pct || 0),
        cost_code: l.cost_code || "CC-MAT",
      }));

      let successMsg: string;
      if (submitIsRevise && submitReviseTarget) {
        await apiFetch(`/api/v1/stage12/boqs/${submitReviseTarget.boq_revision_id}`, {
          method: "PUT",
          body: JSON.stringify({
            project_id: submitReviseTarget.project_id,
            revision_no: submitReviseTarget.revision_no,
            title: submitTitle,
            items: cleanItems,
          }),
        });
        successMsg = `BOQ #${submitReviseTarget.boq_revision_id} revised & resubmitted for Baseline Approval.`;
      } else {
        await apiFetch("/api/v1/stage12/boqs", {
          method: "POST",
          body: JSON.stringify({
            project_id: pid,
            revision_no: boqs.filter((b) => b.project_id === pid).length + 1,
            title: submitTitle,
            items: cleanItems,
          }),
        });
        successMsg = "BOQ Revision submitted for Baseline Approval.";
      }

      completeDrawerWrite(submitGen, successMsg, () => {
        if (!submitIsRevise) {
          setCreateBoqTitle("");
          setCreateBoqLines(createInitialBoqLines());
        }
        setReviseTarget(null);
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  async function decideBoq(id: number, decision: string) {
    if (!requireCurrentAccount()) return;
    try {
      await apiFetch(`/api/v1/stage12/boqs/${id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
      completeCurrentAccountWrite(() => {
        notify(`BOQ #${id} ${decision}.`);
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  async function generateDemand(boqId: number) {
    if (!requireCurrentAccount()) return;
    try {
      const res: any = await apiFetch(`/api/v1/stage12/boqs/${boqId}/generate-demand`, { method: "POST" });
      completeCurrentAccountWrite(() => {
        notify(`Generated ${res.count} time-phased Material Requirement(s).`);
      });
    } catch (err: any) {
      if (isCurrentAccountActive()) notify(err.message, true);
    }
  }

  const estCostTotal = boqLines.reduce((acc, l) => acc + Number(l.quantity || 0) * Number(l.rate || 0), 0);
  const estSellTotal = boqLines.reduce((acc, l) => acc + Number(l.quantity || 0) * Number(l.sell_rate || 0), 0);

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile label="Registered Projects" value={projects.length} accent="default" />
        <StatTile label="Active Project Sites" value={sites.length} accent="copper" />
        <StatTile label="WBS Activities" value={activities.length} accent="default" />
        <StatTile label="Approved Baselines" value={boqs.filter((b) => b.status === "APPROVED").length} accent="forest" />
      </div>

      <SectionCard
        title="Projects & Construction Sites"
        subtitle="Authorized contract registry, branch assignment, team access & site stores"
        actions={
          <>
            {canAddSite && <button onClick={() => openDrawer("site")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Add Site</button>}
            {canCreateProject && <button onClick={() => openDrawer("project")} className="btn-copper"><Plus className="w-3.5 h-3.5" /> New Project</button>}
          </>
        }
      >
        {projects.length === 0 ? <EmptyState text="No projects registered or assigned to you yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">Code</th>
                  <th className="py-2.5 px-3">Project Name</th>
                  <th className="py-2.5 px-3">Sites</th>
                  <th className="py-2.5 px-3 text-right">Contract Value</th>
                  <th className="py-2.5 px-3">Baseline</th>
                  <th className="py-2.5 px-3">Status</th>
                  {canManageMembers && <th className="py-2.5 px-3">Team</th>}
                </tr>
              </thead>
              <tbody>
                {projects.map((p) => {
                  const pSites = sites.filter((s) => s.project_id === p.project_id);
                  return (
                    <tr key={p.project_id} className="border-b border-[#EFEAE0] last:border-0 hover:bg-[#FAF8F4]">
                      <td className="py-2.5 px-3 font-mono text-xs font-semibold">{p.project_code}</td>
                      <td className="py-2.5 px-3 font-medium">{p.project_name}</td>
                      <td className="py-2.5 px-3 text-xs text-[#5D6470]">
                        {pSites.length ? pSites.map((s) => s.site_code).join(", ") : "—"}
                      </td>
                      <td className="py-2.5 px-3 text-right tabular-nums font-medium">{fmtAED(p.contract_value)}</td>
                      <td className="py-2.5 px-3"><StatusBadge status={p.baseline_approved ? "APPROVED" : "PENDING"} /></td>
                      <td className="py-2.5 px-3"><StatusBadge status={p.status} /></td>
                      {canManageMembers && (
                        <td className="py-2.5 px-3">
                          <button onClick={() => openMembers(p)} className="btn-secondary py-1 px-2 text-xs">
                            <Users className="w-3.5 h-3.5" /> Team
                          </button>
                        </td>
                      )}
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <div className="xl:col-span-2">
          <SectionCard
            title="BOQ Revisions & Commercial Baselines"
            subtitle="Materials, Labour, Equipment & Subcontract estimate gate (Segregation of Duties enforced)"
            actions={canCreateWbsBoq && <button onClick={openNewBoq} className="btn-primary"><Plus className="w-3.5 h-3.5" /> New BOQ Revision</button>}
          >
            {boqs.length === 0 ? <EmptyState text="No BOQ revisions yet." /> : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm text-left">
                  <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                    <tr>
                      <th className="py-2.5 px-3">Rev</th>
                      <th className="py-2.5 px-3">Title</th>
                      <th className="py-2.5 px-3 text-right">Baseline Cost</th>
                      <th className="py-2.5 px-3 text-right">Sell Value</th>
                      <th className="py-2.5 px-3">Status</th>
                      <th className="py-2.5 px-3">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {boqs.map((b) => {
                      const selfCreated = b.created_by_id === currentUser.user_id && !canOverrideSoD(currentUser);
                      return (
                        <tr key={b.boq_revision_id} className="border-b border-[#EFEAE0] last:border-0">
                          <td className="py-2.5 px-3 font-mono text-xs font-semibold">#{b.boq_revision_id} · R{b.revision_no}</td>
                          <td className="py-2.5 px-3">
                            <div className="font-medium">{b.title}</div>
                            <div className="text-[11px] text-[#6A717D]">{b.items?.length || 0} line item(s) · Proj #{b.project_id}</div>
                          </td>
                          <td className="py-2.5 px-3 text-right tabular-nums">{fmtAED(b.total_cost_estimate)}</td>
                          <td className="py-2.5 px-3 text-right tabular-nums font-medium">{fmtAED(b.total_sell_value)}</td>
                          <td className="py-2.5 px-3"><StatusBadge status={b.status} /></td>
                          <td className="py-2.5 px-3">
                            <div className="flex flex-wrap gap-1.5">
                              {b.status === "PENDING_APPROVAL" && isApprover && (
                                selfCreated ? (
                                  <span className="text-[11px] text-[#9A5B13] font-medium">Awaiting Peer Review</span>
                                ) : (
                                  <>
                                    <button onClick={() => decideBoq(b.boq_revision_id, "APPROVED")} className="px-2.5 py-1 bg-[#175C47] text-white rounded-md text-xs font-medium">Approve</button>
                                    <button onClick={() => decideBoq(b.boq_revision_id, "REJECTED")} className="px-2.5 py-1 bg-[#B42318] text-white rounded-md text-xs font-medium">Revise</button>
                                  </>
                                )
                              )}
                              {b.status === "REVISION_REQUIRED" && canCreateWbsBoq && (
                                <button onClick={() => openRevise(b)} className="px-2.5 py-1 bg-[#C26D2D] text-white rounded-md text-xs font-medium">Edit & Resubmit</button>
                              )}
                              {b.status === "APPROVED" && canCreateWbsBoq && (
                                <button onClick={() => generateDemand(b.boq_revision_id)} className="px-2.5 py-1 bg-[#15191E] text-white rounded-md text-xs font-medium">Generate Demand</button>
                              )}
                            </div>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            )}
          </SectionCard>
        </div>

        <SectionCard
          title="WBS Schedule"
          subtitle="Activities, dates & dependencies"
          actions={canCreateWbsBoq && <button onClick={() => openDrawer("activity")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Add WBS</button>}
        >
          {activities.length === 0 ? <EmptyState text="No WBS activities." /> : (
            <div className="space-y-2 max-h-96 overflow-y-auto">
              {activities.map((a) => (
                <div key={a.activity_id} className="p-3 rounded-lg border border-[#E4DED3] bg-[#FAF8F4]">
                  <div className="flex items-center justify-between">
                    <span className="font-mono text-xs font-semibold text-[#C26D2D]">{a.activity_code}</span>
                    <StatusBadge status={a.status} />
                  </div>
                  <div className="text-sm font-semibold text-[#171A1F] mt-1">{a.name}</div>
                  <div className="text-[11px] text-[#6A717D] mt-0.5">
                    Proj #{a.project_id} {a.start_date ? `· ${a.start_date} → ${a.end_date || ""}` : ""}
                    {a.depends_on_activity_id ? ` · After #${a.depends_on_activity_id}` : ""}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <Drawer
        open={drawer === "members"}
        onClose={() => {
          activeMemberProjIdRef.current = null;
          closeDrawer();
          setMembers([]);
          setMembersReadyProjectId(null);
          setMembersStale(false);
        }}
        title={`Team Access · ${memberProject?.project_code || ""}`}
        subtitle="Assign staff members permitted to view & act on this project"
      >
        <div className="space-y-5">
          <form onSubmit={addProjectMember} className="space-y-3 p-4 rounded-xl bg-[#FAF8F4] border border-[#E4DED3]">
            <div className="text-xs font-bold text-[#171A1F]">Assign Staff to Project</div>
            <select value={addMemberUserId || String(users[0]?.user_id || "")} onChange={(e) => {
              setAddMemberUserId(e.target.value);
              const u = users.find((x) => String(x.user_id) === e.target.value);
              if (u) setAddMemberRole(u.role);
            }} className="input-field">
              {users.map((u) => <option key={u.user_id} value={u.user_id}>{u.full_name} ({u.role})</option>)}
            </select>
            <input value={addMemberRole} onChange={(e) => setAddMemberRole(e.target.value)} placeholder="Project Role" className="input-field font-mono text-xs" />
            <button
              disabled={membersLoading || membersMutating || membersReadyProjectId !== memberProject?.project_id}
              className="btn-copper w-full py-2 disabled:opacity-50"
            >
              Assign Member
            </button>
          </form>

          {membersStale && memberProject && (
            <div className="flex items-center justify-between gap-2 p-3 rounded-xl bg-[#FDF3E3] border border-[#F5DCB2] text-xs text-[#9A5B13]">
              <span>
                Member list may be stale{membersReloadError ? ` (${membersReloadError})` : ""}.
              </span>
              <button
                type="button"
                onClick={() => loadProjectMembers(memberProject.project_id)}
                disabled={membersLoading}
                className="px-2.5 py-1 rounded bg-[#C26D2D] text-white font-semibold shrink-0 disabled:opacity-50"
              >
                Reload
              </button>
            </div>
          )}

          <div className="space-y-2">
            {membersLoading || membersReadyProjectId !== memberProject?.project_id ? (
              <EmptyState text="Loading project members..." />
            ) : members.length === 0 ? (
              <EmptyState text="No explicit project members yet." />
            ) : (
              members.map((m) => (
                <div key={m.member_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3 bg-white text-sm">
                  <div>
                    <div className="font-semibold text-[#171A1F]">{m.full_name}</div>
                    <div className="font-mono text-xs text-[#6A717D]">{m.email} · {m.project_role}</div>
                  </div>
                  <button
                    type="button"
                    disabled={membersLoading || membersMutating || membersReadyProjectId !== memberProject?.project_id}
                    onClick={() => removeProjectMember(m.user_id)}
                    className="px-2 py-1 text-xs text-[#B42318] hover:bg-[#FEECEB] rounded disabled:opacity-50"
                  >
                    Remove
                  </button>
                </div>
              ))
            )}
          </div>
        </div>
      </Drawer>

      <Drawer open={drawer === "project"} onClose={closeDrawer} title="Register New Construction Project" subtitle="Auto-provisions dedicated Site Store & storage bins">
        <form onSubmit={submitProject} className="space-y-4">
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Project Code</label>
            <input required value={pCode} onChange={(e) => setPCode(e.target.value)} placeholder="PRJ-2026-02" className="input-field font-mono" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Project Name</label>
            <input required value={pName} onChange={(e) => setPName(e.target.value)} placeholder="Jumeirah Commercial Fit-Out" className="input-field" />
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Client (Customer)</label>
            <select value={custId || String(activeCustomers[0]?.customer_id || "")} onChange={(e) => setCustId(e.target.value)} className="input-field">
              {activeCustomers.length === 0 ? <option value="">Add an active Client in Users & Masters first</option> : activeCustomers.map((c) => <option key={c.customer_id} value={c.customer_id}>{c.legal_name}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Company Branch</label>
            <select value={branchId || String(activeBranches[0]?.branch_id || "")} onChange={(e) => setBranchId(e.target.value)} className="input-field">
              {activeBranches.map((b) => <option key={b.branch_id} value={b.branch_id}>{b.name}</option>)}
            </select>
          </div>
          <div>
            <label className="block text-xs font-semibold text-[#5D6470] mb-1">Contract Value (AED)</label>
            <input type="number" step="any" value={contractVal} onChange={(e) => setContractVal(e.target.value)} className="input-field tabular-nums" />
          </div>
          <button className="btn-copper w-full py-2.5">Create Project</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "site"} onClose={closeDrawer} title="Register Project Site">
        <form onSubmit={submitSite} className="space-y-4">
          <select value={siteProjId || String(defaultPid)} onChange={(e) => setSiteProjId(e.target.value)} className="input-field">
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name}</option>)}
          </select>
          <input required value={siteCode} onChange={(e) => setSiteCode(e.target.value)} placeholder="Site Code (e.g. SITE-DXB-02)" className="input-field font-mono" />
          <input required value={siteName} onChange={(e) => setSiteName(e.target.value)} placeholder="Site Name / Plot" className="input-field" />
          <textarea value={siteAddr} onChange={(e) => setSiteAddr(e.target.value)} placeholder="Site Address" className="input-field" rows={2} />
          <button className="btn-copper w-full py-2.5">Save Site</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "activity"} onClose={closeDrawer} title="Add WBS Activity & Dependency">
        <form onSubmit={submitActivity} className="space-y-4">
          <select
            value={actProjId || String(defaultPid)}
            onChange={(e) => {
              setActProjId(e.target.value);
              setActDep("");
            }}
            className="input-field"
          >
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name}</option>)}
          </select>
          <input required value={actCode} onChange={(e) => setActCode(e.target.value)} placeholder="Activity Code (e.g. WBS-1.3)" className="input-field font-mono" />
          <input required value={actName} onChange={(e) => setActName(e.target.value)} placeholder="Activity Name" className="input-field" />
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-[#5D6470] mb-1">Start Date</label>
              <input type="date" value={actStart} onChange={(e) => setActStart(e.target.value)} className="input-field" />
            </div>
            <div>
              <label className="block text-xs text-[#5D6470] mb-1">End Date</label>
              <input type="date" value={actEnd} onChange={(e) => setActEnd(e.target.value)} className="input-field" />
            </div>
          </div>
          <select value={actDep} onChange={(e) => setActDep(e.target.value)} className="input-field">
            <option value="">No Predecessor Dependency</option>
            {actProjectActivities.map((a) => <option key={a.activity_id} value={a.activity_id}>Depends on: {a.activity_code} - {a.name}</option>)}
          </select>
          <button className="btn-copper w-full py-2.5">Save WBS Activity</button>
        </form>
      </Drawer>

      <Drawer
        open={drawer === "boq" || drawer === "revise"}
        onClose={closeDrawer}
        title={drawer === "revise" ? `Revise & Resubmit BOQ #${reviseTarget?.boq_revision_id}` : "Prepare Multi-Line BOQ & Estimate"}
        subtitle="Combine Material, Labour, Equipment & Subcontract lines"
      >
        <form onSubmit={submitBoq} className="space-y-4">
          {drawer !== "revise" && (
            <select
              value={boqProjId || String(defaultPid)}
              onChange={(e) => {
                const nextPid = Number(e.target.value);
                setBoqProjId(e.target.value);
                const validActs = new Set(activities.filter((a) => a.project_id === nextPid).map((a) => String(a.activity_id)));
                setCreateBoqLines((prev) =>
                  prev.map((l) => (l.activity_id && !validActs.has(String(l.activity_id)) ? { ...l, activity_id: "" } : l))
                );
              }}
              className="input-field"
            >
              {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name}</option>)}
            </select>
          )}
          <input required value={boqTitle} onChange={(e) => setBoqTitle(e.target.value)} placeholder="Revision Title" className="input-field" />

          <div className="space-y-3">
            {boqLines.map((line, idx) => (
              <div key={idx} className="p-3 rounded-xl border border-[#E4DED3] bg-[#FAF8F4] space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <div className="grid grid-cols-3 gap-2 flex-1">
                    <input value={line.item_no} onChange={(e) => updateLine(idx, "item_no", e.target.value)} placeholder="No" className="input-field font-mono text-xs" />
                    <select value={line.cost_type} onChange={(e) => updateLine(idx, "cost_type", e.target.value)} className="input-field text-xs">
                      <option value="MATERIAL">Material</option>
                      <option value="LABOUR">Labour</option>
                      <option value="EQUIPMENT">Equipment</option>
                      <option value="SUBCONTRACT">Subcontract</option>
                    </select>
                    <select value={line.activity_id} onChange={(e) => updateLine(idx, "activity_id", e.target.value)} className="input-field text-xs">
                      <option value="">WBS Activity</option>
                      {boqProjectActivities.map((a) => <option key={a.activity_id} value={a.activity_id}>{a.activity_code}</option>)}
                    </select>
                  </div>
                  {boqLines.length > 1 && (
                    <button type="button" onClick={() => setBoqLines(boqLines.filter((_, i) => i !== idx))} className="p-1.5 text-[#B42318] hover:bg-[#FEECEB] rounded">
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  )}
                </div>

                {line.cost_type === "MATERIAL" && (
                  <select value={line.material_id} onChange={(e) => updateLine(idx, "material_id", e.target.value)} className="input-field text-xs">
                    <option value="">Select Material Master</option>
                    {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code} - {m.description}</option>)}
                  </select>
                )}

                <input required value={line.description} onChange={(e) => updateLine(idx, "description", e.target.value)} placeholder="Description" className="input-field text-xs" />

                <div className="grid grid-cols-5 gap-2">
                  <input type="number" step="any" value={line.quantity} onChange={(e) => updateLine(idx, "quantity", e.target.value)} placeholder="Qty" className="input-field text-xs tabular-nums" />
                  <input value={line.uom} onChange={(e) => updateLine(idx, "uom", e.target.value)} placeholder="UOM" className="input-field text-xs" />
                  <input type="number" step="any" value={line.rate} onChange={(e) => updateLine(idx, "rate", e.target.value)} placeholder="Cost" className="input-field text-xs tabular-nums" />
                  <input type="number" step="any" value={line.sell_rate} onChange={(e) => updateLine(idx, "sell_rate", e.target.value)} placeholder="Sell" className="input-field text-xs tabular-nums" />
                  <input type="number" step="any" value={line.wastage_pct} onChange={(e) => updateLine(idx, "wastage_pct", e.target.value)} placeholder="Waste%" className="input-field text-xs tabular-nums" />
                </div>
              </div>
            ))}
          </div>

          <button type="button" onClick={addBoqLine} className="btn-secondary w-full"><Plus className="w-3.5 h-3.5" /> Add Another BOQ Line</button>

          <div className="p-3 rounded-xl bg-[#EDE8DF] flex justify-between text-xs font-semibold">
            <span>Est. Cost: {fmtAED(estCostTotal)}</span>
            <span>Contract Sell: {fmtAED(estSellTotal)}</span>
          </div>

          <button className="btn-copper w-full py-2.5">Submit BOQ Baseline</button>
        </form>
      </Drawer>
    </div>
  );
}

export function Stage2Sourcing({
  currentUser,
  selectedProjectId,
  projects,
  materials,
  suppliers,
  requirements,
  prs,
  quotes,
  lpos,
  onRefresh,
  notify,
}: Stage12Props) {
  const [drawer, setDrawer] = useState<null | "quote" | "lpo">(null);
  const defaultPid = selectedProjectId || projects[0]?.project_id || "";

  const [qPrId, setQPrId] = useState<string>("");
  const [qSupId, setQSupId] = useState<string>("");
  const [qRate, setQRate] = useState("2.85");
  const [qFreight, setQFreight] = useState("150");
  const [qLead, setQLead] = useState("3");

  const [poProjId, setPoProjId] = useState<string>("");
  const [poSupId, setPoSupId] = useState<string>("");
  const [poPrId, setPoPrId] = useState<string>("");
  const [poNo, setPoNo] = useState(`LPO-${Date.now().toString().slice(-4)}`);
  const [poMatId, setPoMatId] = useState<string>("");
  const [poQty, setPoQty] = useState("1000");
  const [poRate, setPoRate] = useState("2.85");

  const isApprover = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER"].includes(currentUser.role);
  const canProcure = ["ADMIN", "PROJECT_MANAGER", "PROCUREMENT_OFFICER", "ESTIMATOR_QS"].includes(currentUser.role);
  const canRaisePr = canProcure || currentUser.role === "SITE_ENGINEER";
  const canReserve = ["ADMIN", "PROJECT_MANAGER", "PROCUREMENT_OFFICER", "STOREKEEPER"].includes(currentUser.role);
  const activeSuppliers = suppliers.filter((s) => s.approval_status !== "INACTIVE");
  const activeMaterials = materials.filter((m) => m.status !== "INACTIVE");

  async function reserveReq(id: number) {
    try {
      await apiFetch(`/api/v1/stage12/requirements/${id}/reserve`, { method: "POST" });
      notify("Stock reserved for project requirement.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function raisePr(id: number) {
    try {
      await apiFetch(`/api/v1/stage12/requirements/${id}/raise-pr`, { method: "POST" });
      notify("Purchase Requisition raised & queued for PM approval.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function decidePr(id: number, decision: string) {
    try {
      await apiFetch(`/api/v1/stage12/prs/${id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
      notify(`PR #${id} ${decision}.`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function submitQuote(e: React.FormEvent) {
    e.preventDefault();
    const prId = Number(qPrId || prs[0]?.pr_id);
    const supId = Number(qSupId || activeSuppliers[0]?.supplier_id);
    if (!prId || !supId) return notify("PR and active Supplier required.", true);
    try {
      await apiFetch("/api/v1/stage12/quotes", {
        method: "POST",
        body: JSON.stringify({
          pr_id: prId,
          supplier_id: supId,
          unit_rate_ex_vat: Number(qRate),
          freight_landed_cost: Number(qFreight),
          lead_time_days: Number(qLead),
        }),
      });
      setDrawer(null);
      notify("RFQ Supplier Quote recorded (VAT-exclusive landed cost computed).");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function selectQuote(quoteId: number) {
    try {
      await apiFetch(`/api/v1/stage12/quotes/${quoteId}/select`, { method: "POST" });
      notify("Winning supplier quote selected.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  const effPoProjId = Number(poProjId || defaultPid || 0);
  const projectApprovedPrs = prs.filter((p) => p.status === "APPROVED" && p.project_id === effPoProjId);

  async function submitLpo(e: React.FormEvent) {
    e.preventDefault();
    const pid = effPoProjId;
    const supId = Number(poSupId || activeSuppliers[0]?.supplier_id);
    const matId = Number(poMatId || activeMaterials[0]?.material_id);
    if (!pid || !supId || !matId) return notify("Project, active Supplier, and active Material required.", true);
    if (poPrId && !projectApprovedPrs.some((p) => p.pr_id === Number(poPrId))) {
      return notify("Selected PR does not belong to the chosen project.", true);
    }
    try {
      await apiFetch("/api/v1/stage12/lpos", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: supId,
          project_id: pid,
          pr_id: poPrId ? Number(poPrId) : null,
          po_no: poNo,
          items: [{ material_id: matId, quantity: Number(poQty), uom: "Kg", unit_rate_ex_vat: Number(poRate) }],
        }),
      });
      setPoNo(`LPO-${Date.now().toString().slice(-4)}`);
      setPoPrId("");
      setDrawer(null);
      notify("LPO created & queued for commitment approval.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function decideLpo(id: number, decision: string) {
    try {
      await apiFetch(`/api/v1/stage12/lpos/${id}/decision`, { method: "POST", body: JSON.stringify({ decision }) });
      notify(`LPO #${id} ${decision}.`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile label="Material Demands" value={requirements.length} />
        <StatTile label="Pending Shortages" value={requirements.filter((r) => Number(r.shortage_qty) > 0 && r.reservation_status === "UNRESERVED").length} accent="crimson" />
        <StatTile label="Open PRs" value={prs.filter((p) => p.status === "PENDING_APPROVAL").length} accent="copper" />
        <StatTile label="Issued LPOs" value={lpos.filter((l) => l.status === "ISSUED").length} accent="forest" />
      </div>

      <SectionCard title="Time-Phased Material Demand & Supply Check" subtitle="On-hand, reserved, site stock, inbound & shortage decisions">
        {requirements.length === 0 ? <EmptyState text="Approve a BOQ Revision in Stage 1 and click Generate Demand." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">Req</th>
                  <th className="py-2.5 px-3">Material</th>
                  <th className="py-2.5 px-3 text-right">Required</th>
                  <th className="py-2.5 px-3 text-right">On-Hand</th>
                  <th className="py-2.5 px-3 text-right">Site Stock</th>
                  <th className="py-2.5 px-3 text-right">Inbound</th>
                  <th className="py-2.5 px-3 text-right">Shortage</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">Decision</th>
                </tr>
              </thead>
              <tbody>
                {requirements.map((r) => {
                  const mat = materials.find((m) => m.material_id === r.material_id);
                  return (
                    <tr key={r.requirement_id} className="border-b border-[#EFEAE0] last:border-0">
                      <td className="py-2.5 px-3 font-mono text-xs">#{r.requirement_id}</td>
                      <td className="py-2.5 px-3 font-medium">{mat ? `${mat.item_code} · ${mat.description}` : `Mat #${r.material_id}`}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{r.required_qty}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{r.on_hand_qty}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{r.project_stock_qty}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{r.inbound_qty}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums font-bold text-[#B42318]">{r.shortage_qty}</td>
                      <td className="py-2.5 px-3"><StatusBadge status={r.reservation_status} /></td>
                      <td className="py-2.5 px-3">
                        {Number(r.shortage_qty) === 0 && r.reservation_status === "UNRESERVED" && canReserve && (
                          <button onClick={() => reserveReq(r.requirement_id)} className="px-2.5 py-1 bg-[#175C47] text-white rounded-md text-xs">Reserve</button>
                        )}
                        {Number(r.shortage_qty) > 0 && r.reservation_status === "UNRESERVED" && canRaisePr && (
                          <button onClick={() => raisePr(r.requirement_id)} className="px-2.5 py-1 bg-[#C26D2D] text-white rounded-md text-xs font-medium">Raise PR</button>
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SectionCard title="Purchase Requisitions (PR)" subtitle="Linked to project requirements">
          {prs.length === 0 ? <EmptyState text="No PRs raised yet." /> : (
            <div className="space-y-2">
              {prs.map((pr) => {
                const selfCreated = pr.requested_by === currentUser.user_id && !canOverrideSoD(currentUser);
                return (
                  <div key={pr.pr_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4]">
                    <div>
                      <div className="font-mono text-xs font-semibold">{pr.pr_no} · Proj #{pr.project_id}</div>
                      <div className="text-xs text-[#6A717D]">Required Date: {pr.required_date}</div>
                    </div>
                    <div className="flex items-center gap-2">
                      <StatusBadge status={pr.status} />
                      {pr.status === "PENDING_APPROVAL" && isApprover && (
                        selfCreated ? (
                          <span className="text-[11px] text-[#9A5B13]">Awaiting Peer Review</span>
                        ) : (
                          <>
                            <button onClick={() => decidePr(pr.pr_id, "APPROVED")} className="px-2.5 py-1 bg-[#175C47] text-white rounded text-xs">Approve</button>
                            <button onClick={() => decidePr(pr.pr_id, "REJECTED")} className="px-2.5 py-1 bg-[#B42318] text-white rounded text-xs">Reject</button>
                          </>
                        )
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="RFQ & Supplier Comparison"
          subtitle="Ranked by VAT-exclusive landed cost"
          actions={canProcure && <button onClick={() => setDrawer("quote")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Add RFQ Quote</button>}
        >
          {quotes.length === 0 ? <EmptyState text="No RFQ supplier quotes recorded yet." /> : (
            <div className="space-y-2">
              {quotes.map((q) => {
                const sup = suppliers.find((s) => s.supplier_id === q.supplier_id);
                return (
                  <div key={q.quote_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4]">
                    <div>
                      <div className="text-sm font-semibold">{sup?.legal_name || `Supplier #${q.supplier_id}`} (PR #{q.pr_id})</div>
                      <div className="text-xs text-[#6A717D] tabular-nums">
                        Landed Ex-VAT: <strong className="text-[#171A1F]">{fmtAED(q.vat_excl_landed_total)}</strong> · Freight: {fmtAED(q.freight_landed_cost)} · {q.lead_time_days}d
                      </div>
                    </div>
                    {q.is_selected ? (
                      <StatusBadge status="APPROVED" />
                    ) : canProcure ? (
                      <button onClick={() => selectQuote(q.quote_id)} className="btn-primary text-xs py-1 px-2.5">Select Winner</button>
                    ) : null}
                  </div>
                );
              })}
            </div>
          )}
        </SectionCard>
      </div>

      <SectionCard
        title="Local Purchase Orders (LPO) — Committed Cost"
        subtitle="Approving an LPO records committed cost separately from actuals"
        actions={canProcure && <button onClick={() => setDrawer("lpo")} className="btn-copper"><Plus className="w-3.5 h-3.5" /> Issue LPO</button>}
      >
        {lpos.length === 0 ? <EmptyState text="No LPOs issued yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">LPO No</th>
                  <th className="py-2.5 px-3">Project</th>
                  <th className="py-2.5 px-3 text-right">Subtotal (Ex-VAT)</th>
                  <th className="py-2.5 px-3 text-right">VAT (5%)</th>
                  <th className="py-2.5 px-3 text-right">Total</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {lpos.map((po) => {
                  const selfCreated = po.created_by_id === currentUser.user_id && !canOverrideSoD(currentUser);
                  return (
                    <tr key={po.po_id} className="border-b border-[#EFEAE0] last:border-0">
                      <td className="py-2.5 px-3 font-mono text-xs font-semibold">{po.po_no}</td>
                      <td className="py-2.5 px-3">Proj #{po.project_id}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{fmtAED(po.subtotal_ex_vat)}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums">{fmtAED(po.vat_amount)}</td>
                      <td className="py-2.5 px-3 text-right tabular-nums font-semibold">{fmtAED(po.total_amount)}</td>
                      <td className="py-2.5 px-3"><StatusBadge status={po.status} /></td>
                      <td className="py-2.5 px-3">
                        {po.status === "PENDING_APPROVAL" && isApprover && (
                          selfCreated ? (
                            <span className="text-[11px] text-[#9A5B13]">Awaiting Peer Review</span>
                          ) : (
                            <button onClick={() => decideLpo(po.po_id, "APPROVED")} className="px-2.5 py-1 bg-[#175C47] text-white rounded text-xs font-medium">Approve & Issue</button>
                          )
                        )}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <Drawer open={drawer === "quote"} onClose={() => setDrawer(null)} title="Record RFQ Supplier Quote">
        <form onSubmit={submitQuote} className="space-y-4">
          <select value={qPrId || String(prs[0]?.pr_id || "")} onChange={(e) => setQPrId(e.target.value)} className="input-field">
            {prs.map((p) => <option key={p.pr_id} value={p.pr_id}>{p.pr_no} ({p.status})</option>)}
          </select>
          <select value={qSupId || String(activeSuppliers[0]?.supplier_id || "")} onChange={(e) => setQSupId(e.target.value)} className="input-field">
            {activeSuppliers.map((s) => <option key={s.supplier_id} value={s.supplier_id}>{s.legal_name}</option>)}
          </select>
          <div className="grid grid-cols-3 gap-2">
            <input type="number" step="any" value={qRate} onChange={(e) => setQRate(e.target.value)} placeholder="Unit Rate" className="input-field" />
            <input type="number" step="any" value={qFreight} onChange={(e) => setQFreight(e.target.value)} placeholder="Freight Cost" className="input-field" />
            <input type="number" value={qLead} onChange={(e) => setQLead(e.target.value)} placeholder="Lead Days" className="input-field" />
          </div>
          <button className="btn-copper w-full py-2.5">Save Supplier Quote</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "lpo"} onClose={() => setDrawer(null)} title="Create Local Purchase Order (LPO)">
        <form onSubmit={submitLpo} className="space-y-4">
          <select
            value={poProjId || String(defaultPid)}
            onChange={(e) => {
              setPoProjId(e.target.value);
              setPoPrId("");
            }}
            className="input-field"
          >
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name}</option>)}
          </select>
          <select value={poSupId || String(activeSuppliers[0]?.supplier_id || "")} onChange={(e) => setPoSupId(e.target.value)} className="input-field">
            {activeSuppliers.map((s) => <option key={s.supplier_id} value={s.supplier_id}>{s.legal_name}</option>)}
          </select>
          <select value={poPrId} onChange={(e) => setPoPrId(e.target.value)} className="input-field">
            <option value="">Optional Approved PR</option>
            {projectApprovedPrs.map((p) => <option key={p.pr_id} value={p.pr_id}>{p.pr_no}</option>)}
          </select>
          <input required value={poNo} onChange={(e) => setPoNo(e.target.value)} placeholder="LPO Number" className="input-field font-mono" />
          <div className="grid grid-cols-3 gap-2">
            <select value={poMatId || String(activeMaterials[0]?.material_id || "")} onChange={(e) => setPoMatId(e.target.value)} className="input-field">
              {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code}</option>)}
            </select>
            <input type="number" step="any" value={poQty} onChange={(e) => setPoQty(e.target.value)} placeholder="Qty" className="input-field" />
            <input type="number" step="any" value={poRate} onChange={(e) => setPoRate(e.target.value)} placeholder="Ex-VAT Rate" className="input-field" />
          </div>
          <button className="btn-copper w-full py-2.5">Create LPO</button>
        </form>
      </Drawer>
    </div>
  );
}
