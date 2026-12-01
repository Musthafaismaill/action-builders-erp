"use client";

import React, { useEffect, useRef, useState } from "react";
import { Paperclip, Plus } from "lucide-react";
import { apiFetch, apiUploadFile, fmtAED, openAttachment, PaginatedResponse, SessionUser, unwrapList } from "@/lib/api";
import { Drawer, EmptyState, SectionCard, StatTile, StatusBadge } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
interface Stage34Props {
  currentUser: SessionUser;
  selectedProjectId: number | null;
  projects: any[];
  lpos: any[];
  warehouses: any[];
  locations: any[];
  materials: any[];
  grns: any[];
  stockLedger: any[];
  stockLedgerTotal?: number;
  workOrders: any[];
  activities: any[];
  employees: any[];
  assignments: any[];
  dailyProgress: any[];
  inspections: any[];
  onRefresh: () => void;
  notify: (msg: string, isErr?: boolean) => void;
}

export function Stage3Inventory({
  currentUser,
  selectedProjectId,
  projects,
  lpos,
  warehouses,
  locations,
  materials,
  grns,
  stockLedger,
  stockLedgerTotal,
  workOrders,
  onRefresh,
  notify,
}: Stage34Props) {
  const [drawer, setDrawer] = useState<null | "grn" | "transfer" | "issue">(null);
  const defaultPid = selectedProjectId || projects[0]?.project_id || "";

  const [poId, setPoId] = useState<string>("");
  const [whId, setWhId] = useState<string>("");
  const [grnNo, setGrnNo] = useState(`GRN-${Date.now().toString().slice(-4)}`);
  const [dnNo, setDnNo] = useState("DN-1001");
  const [batchRef, setBatchRef] = useState("BATCH-2026-A");
  const [photoRef, setPhotoRef] = useState("");
  const [uploadingGrnFile, setUploadingGrnFile] = useState(false);
  const [grnFileKey, setGrnFileKey] = useState(0);
  const [ledgerLimit, setLedgerLimit] = useState(20);
  const [extraLedger, setExtraLedger] = useState<any[]>([]);
  const [loadingMoreLedger, setLoadingMoreLedger] = useState(false);
  const grnDrawerGenRef = useRef(0);

  useEffect(() => {
    setExtraLedger([]);
  }, [stockLedger, selectedProjectId]);

  const combinedLedger = React.useMemo(() => {
    const seen = new Set(stockLedger.map((s) => s.stock_txn_id));
    return [...stockLedger, ...extraLedger.filter((s) => !seen.has(s.stock_txn_id))];
  }, [stockLedger, extraLedger]);
  const totalLedgerCount = Math.max(stockLedgerTotal ?? combinedLedger.length, combinedLedger.length);

  async function handleLoadMoreLedger() {
    const nextLimit = ledgerLimit + 20;
    if (nextLimit <= combinedLedger.length || combinedLedger.length >= totalLedgerCount) {
      setLedgerLimit(nextLimit);
      return;
    }
    setLoadingMoreLedger(true);
    try {
      const q = selectedProjectId ? `&project_id=${selectedProjectId}` : "";
      const res = await apiFetch<any[] | PaginatedResponse<any>>(
        `/api/v1/stage34/stock-ledger?limit=50&offset=${combinedLedger.length}${q}`
      );
      const nextRows = unwrapList(res);
      setExtraLedger((prev) => [...prev, ...nextRows]);
      setLedgerLimit(nextLimit);
    } catch (err: any) {
      notify(err.message, true);
    } finally {
      setLoadingMoreLedger(false);
    }
  }
  const grnUploadSeqRef = useRef(0);
  const grnContextRef = useRef("");
  const [matId, setMatId] = useState<string>("");
  const [accQty, setAccQty] = useState("950");
  const [rejQty, setRejQty] = useState("50");

  const [trProjId, setTrProjId] = useState<string>("");
  const [trFromLoc, setTrFromLoc] = useState<string>("");
  const [trToLoc, setTrToLoc] = useState<string>("");
  const [trQty, setTrQty] = useState("100");

  const [issWoId, setIssWoId] = useState<string>("");
  const [issLocId, setIssLocId] = useState<string>("");
  const [issQty, setIssQty] = useState("100");

  const canHandleStock = ["ADMIN", "PROJECT_MANAGER", "STOREKEEPER", "SITE_ENGINEER"].includes(currentUser.role);
  const canResolveQuarantine = canHandleStock || currentUser.role === "QA_QC_INSPECTOR";
  const activeMaterials = materials.filter((m) => m.status !== "INACTIVE");

  const effGrnPoId = Number(poId || lpos[0]?.po_id || 0);
  const selectedGrnPo = lpos.find((p) => p.po_id === effGrnPoId);
  const effGrnPid = selectedGrnPo?.project_id || Number(defaultPid || 0);
  const currentGrnContext = `${drawer === "grn" ? "grn" : "closed"}:${effGrnPid}:${effGrnPoId}`;
  grnContextRef.current = currentGrnContext;
  const prevGrnContextRef = useRef(currentGrnContext);

  useEffect(() => {
    if (prevGrnContextRef.current === currentGrnContext) return;
    const prevWasOpen = !prevGrnContextRef.current.startsWith("closed:");
    prevGrnContextRef.current = currentGrnContext;
    if (prevWasOpen) {
      grnUploadSeqRef.current += 1;
      setUploadingGrnFile(false);
      setPhotoRef("");
      setGrnFileKey((k) => k + 1);
    }
  }, [currentGrnContext]);

  function resetGrnUploadState() {
    grnUploadSeqRef.current += 1;
    setUploadingGrnFile(false);
    setPhotoRef("");
    setGrnFileKey((k) => k + 1);
  }

  function openGrnDrawer() {
    grnDrawerGenRef.current += 1;
    resetGrnUploadState();
    setDrawer("grn");
  }

  function closeGrnDrawer() {
    grnDrawerGenRef.current += 1;
    resetGrnUploadState();
    setDrawer(null);
  }

  async function handleGrnFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!effGrnPid) return notify("Select an ISSUED LPO or Project first.", true);
    const capturedContext = currentGrnContext;
    const reqId = ++grnUploadSeqRef.current;
    setUploadingGrnFile(true);
    try {
      const uploaded = await apiUploadFile(effGrnPid, "GRN", file);
      if (reqId !== grnUploadSeqRef.current || grnContextRef.current !== capturedContext) return;
      setPhotoRef(uploaded.url);
      notify(`Uploaded ${uploaded.original_filename} safely.`);
    } catch (err: any) {
      if (reqId === grnUploadSeqRef.current && grnContextRef.current === capturedContext) {
        notify(err.message, true);
      }
    } finally {
      if (reqId === grnUploadSeqRef.current) {
        setUploadingGrnFile(false);
      }
    }
  }

  async function postGrn(e: React.FormEvent) {
    e.preventDefault();
    if (uploadingGrnFile) return notify("Wait for the GRN attachment upload to finish.", true);
    const submitGen = grnDrawerGenRef.current;
    const effPoId = Number(poId || lpos[0]?.po_id);
    const effWhId = Number(whId || warehouses[0]?.warehouse_id);
    const effMatId = Number(matId || activeMaterials[0]?.material_id);
    if (!effPoId || !effWhId || !effMatId) return notify("LPO, Warehouse, and Material required.", true);
    try {
      const delQty = Number(accQty) + Number(rejQty);
      await apiFetch("/api/v1/stage34/grns", {
        method: "POST",
        body: JSON.stringify({
          po_id: effPoId,
          warehouse_id: effWhId,
          grn_no: grnNo,
          delivery_note_no: dnNo,
          photo_ref: photoRef || null,
          items: [
            {
              material_id: effMatId,
              delivered_qty: delQty,
              accepted_qty: Number(accQty),
              rejected_qty: Number(rejQty),
              batch_serial_ref: batchRef || null,
            },
          ],
        }),
      });
      if (grnDrawerGenRef.current === submitGen) {
        setGrnNo(`GRN-${Date.now().toString().slice(-4)}`);
        resetGrnUploadState();
        setDrawer(null);
      }
      notify("GRN posted (accepted to usable stock, rejected routed to Quarantine).");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function resolveQuarantine(grnId: number, action: string) {
    try {
      await apiFetch(`/api/v1/stage34/grns/${grnId}/quarantine-resolve?action=${action}&claim_ref=CLM-${grnId}`, {
        method: "POST",
      });
      notify(`Quarantine resolved on GRN #${grnId} (${action}).`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function submitTransfer(e: React.FormEvent) {
    e.preventDefault();
    const pid = Number(trProjId || defaultPid);
    const effMat = Number(matId || activeMaterials[0]?.material_id);
    const fromL = Number(trFromLoc || locations[0]?.location_id);
    const toL = Number(trToLoc || locations[1]?.location_id || locations[0]?.location_id);
    if (!pid || !effMat || !fromL || !toL) return notify("Missing transfer fields.", true);
    if (locations.length < 2 || fromL === toL) {
      return notify("Stock transfer requires two distinct storage locations.", true);
    }
    try {
      await apiFetch("/api/v1/stage34/stock/transfer", {
        method: "POST",
        body: JSON.stringify({
          project_id: pid,
          material_id: effMat,
          from_location_id: fromL,
          to_location_id: toL,
          qty: Number(trQty),
          source_doc_ref: `TRF-${Date.now().toString().slice(-4)}`,
        }),
      });
      setDrawer(null);
      notify("Stock transfer dispatched & accepted into target location.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function issueToWo(e: React.FormEvent) {
    e.preventDefault();
    const wo = workOrders.find((w) => w.work_order_id === Number(issWoId || workOrders[0]?.work_order_id));
    if (!wo) return notify("Select a Work Order", true);
    const effMat = Number(matId || activeMaterials[0]?.material_id);
    const effLoc = Number(issLocId || locations[0]?.location_id);
    try {
      await apiFetch("/api/v1/stage34/stock/issue-work-order", {
        method: "POST",
        body: JSON.stringify({
          project_id: wo.project_id,
          work_order_id: wo.work_order_id,
          material_id: effMat,
          from_location_id: effLoc,
          qty: Number(issQty),
          source_doc_ref: `ISS-${Date.now().toString().slice(-4)}`,
        }),
      });
      setDrawer(null);
      notify("Materials issued to approved Work Order.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile label="GRNs Posted" value={grns.length} />
        <StatTile label="Quarantine Flags" value={grns.filter((g) => g.status.includes("QUARANTINE")).length} accent="crimson" />
        <StatTile label="Work Order Issues" value={stockLedger.filter((s) => s.txn_type === "ISSUE_WO").length} accent="copper" />
        <StatTile label="Stock Ledger Txns" value={stockLedger.length} accent="forest" />
      </div>

      <SectionCard
        title="Goods Receipt Notes (GRN) & Quarantine Control"
        subtitle="Inspect quantity, batch/serial, delivery note & isolate rejected items"
        actions={
          canHandleStock && (
            <>
              <button onClick={() => setDrawer("transfer")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Transfer Stock</button>
              <button onClick={() => setDrawer("issue")} className="btn-primary"><Plus className="w-3.5 h-3.5" /> Issue to Work Order</button>
              <button onClick={openGrnDrawer} className="btn-copper"><Plus className="w-3.5 h-3.5" /> Post GRN</button>
            </>
          )
        }
      >
        {grns.length === 0 ? <EmptyState text="No GRNs posted yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">GRN No</th>
                  <th className="py-2.5 px-3">Delivery Note</th>
                  <th className="py-2.5 px-3">Accepted / Rejected</th>
                  <th className="py-2.5 px-3">Photo / Proof</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">Quarantine Resolution</th>
                </tr>
              </thead>
              <tbody>
                {grns.map((g) => (
                  <tr key={g.grn_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs font-semibold">{g.grn_no}</td>
                    <td className="py-2.5 px-3">{g.delivery_note_no}</td>
                    <td className="py-2.5 px-3 tabular-nums">
                      {(g.items || []).map((i: any) => `${i.accepted_qty} acc / ${i.rejected_qty} rej`).join(", ")}
                    </td>
                    <td className="py-2.5 px-3">
                      {g.photo_ref ? (
                        <button onClick={() => openAttachment(g.photo_ref).catch((err) => notify(err.message, true))} className="inline-flex items-center gap-1 text-xs font-medium text-[#C26D2D] hover:underline">
                          <Paperclip className="w-3.5 h-3.5" /> View
                        </button>
                      ) : "—"}
                    </td>
                    <td className="py-2.5 px-3"><StatusBadge status={g.status} /></td>
                    <td className="py-2.5 px-3">
                      {(g.status === "PARTIAL_QUARANTINE" || g.status === "REJECTED_QUARANTINED") && canResolveQuarantine && (
                        <div className="flex gap-1.5">
                          <button onClick={() => resolveQuarantine(g.grn_id, "CLAIM")} className="px-2 py-1 bg-[#C26D2D] text-white rounded text-xs">Claim</button>
                          <button onClick={() => resolveQuarantine(g.grn_id, "RETURN_TO_VENDOR")} className="px-2 py-1 bg-[#B42318] text-white rounded text-xs">Return</button>
                          <button onClick={() => resolveQuarantine(g.grn_id, "ACCEPTED_BALANCE")} className="px-2 py-1 bg-[#175C47] text-white rounded text-xs">Accept Bal</button>
                        </div>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </SectionCard>

      <SectionCard title="Stock Ledger Audit Trail" subtitle="Every GRN receipt, quarantine, transfer & work-order issue">
        {stockLedger.length === 0 ? <EmptyState text="No stock transactions recorded yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">Txn ID</th>
                  <th className="py-2.5 px-3">Type</th>
                  <th className="py-2.5 px-3">Source Ref</th>
                  <th className="py-2.5 px-3">Material</th>
                  <th className="py-2.5 px-3">Location</th>
                  <th className="py-2.5 px-3 text-right">Qty Delta</th>
                </tr>
              </thead>
              <tbody>
                {combinedLedger.slice(0, ledgerLimit).map((s) => (
                  <tr key={s.stock_txn_id} className="border-b border-[#EFEAE0] last:border-0">
                    <td className="py-2.5 px-3 font-mono text-xs">#{s.stock_txn_id}</td>
                    <td className="py-2.5 px-3"><StatusBadge status={s.txn_type} /></td>
                    <td className="py-2.5 px-3 font-mono text-xs">{s.source_doc_ref}</td>
                    <td className="py-2.5 px-3">Mat #{s.material_id}</td>
                    <td className="py-2.5 px-3">Loc #{s.location_id}</td>
                    <td className={`py-2.5 px-3 text-right font-mono font-semibold tabular-nums ${Number(s.qty_delta) >= 0 ? "text-[#146C43]" : "text-[#B42318]"}`}>
                      {s.qty_delta}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-[#6A717D]">
              <span>
                Showing {Math.min(ledgerLimit, combinedLedger.length)} of {totalLedgerCount} transaction(s)
              </span>
              {(combinedLedger.length > ledgerLimit || combinedLedger.length < totalLedgerCount) && (
                <button
                  type="button"
                  disabled={loadingMoreLedger}
                  onClick={handleLoadMoreLedger}
                  className="btn-secondary text-xs py-1 px-3"
                >
                  {loadingMoreLedger
                    ? "Loading..."
                    : `Load More (${Math.max(0, totalLedgerCount - Math.min(ledgerLimit, combinedLedger.length))} remaining)`}
                </button>
              )}
            </div>
          </div>
        )}
      </SectionCard>

      <Drawer
        open={drawer === "grn"}
        onClose={closeGrnDrawer}
        title="Delivery Inspection & Post GRN"
      >
        <form onSubmit={postGrn} className="space-y-4">
          <select
            value={poId || String(lpos[0]?.po_id || "")}
            onChange={(e) => {
              setPoId(e.target.value);
              resetGrnUploadState();
            }}
            className="input-field"
          >
            {lpos.map((po) => <option key={po.po_id} value={po.po_id}>{po.po_no} ({po.status})</option>)}
          </select>
          <select value={whId || String(warehouses[0]?.warehouse_id || "")} onChange={(e) => setWhId(e.target.value)} className="input-field">
            {warehouses.map((w) => <option key={w.warehouse_id} value={w.warehouse_id}>{w.name}</option>)}
          </select>
          <div className="grid grid-cols-2 gap-3">
            <input required value={grnNo} onChange={(e) => setGrnNo(e.target.value)} placeholder="GRN No" className="input-field font-mono" />
            <input required value={dnNo} onChange={(e) => setDnNo(e.target.value)} placeholder="Delivery Note No" className="input-field font-mono" />
          </div>
          <input value={batchRef} onChange={(e) => setBatchRef(e.target.value)} placeholder="Batch / Serial Ref" className="input-field font-mono" />
          <div className="p-3 rounded-xl bg-[#FAF8F4] border border-[#E4DED3] space-y-2">
            <label className="block text-xs font-semibold text-[#5D6470]">Attach Delivery Note / Photo (JPEG, PNG, WebP, PDF · Max 10 MB)</label>
            <input key={grnFileKey} type="file" accept=".jpg,.jpeg,.png,.webp,.pdf" onChange={handleGrnFileUpload} className="block w-full text-xs text-[#5D6470]" />
            {uploadingGrnFile && <div className="text-xs text-[#C26D2D]">Uploading securely...</div>}
            <input value={photoRef} onChange={(e) => setPhotoRef(e.target.value)} placeholder="Attachment URL (auto-filled after upload)" className="input-field text-xs font-mono" />
          </div>
          <div className="grid grid-cols-3 gap-2">
            <select value={matId || String(activeMaterials[0]?.material_id || "")} onChange={(e) => setMatId(e.target.value)} className="input-field">
              {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code}</option>)}
            </select>
            <input type="number" step="any" value={accQty} onChange={(e) => setAccQty(e.target.value)} placeholder="Accepted" className="input-field tabular-nums" />
            <input type="number" step="any" value={rejQty} onChange={(e) => setRejQty(e.target.value)} placeholder="Rejected" className="input-field tabular-nums" />
          </div>
          <button disabled={uploadingGrnFile} className="btn-copper w-full py-2.5 disabled:opacity-50">
            {uploadingGrnFile ? "Uploading Attachment..." : "Post GRN"}
          </button>
        </form>
      </Drawer>

      <Drawer open={drawer === "transfer"} onClose={() => setDrawer(null)} title="Inter-Store Stock Transfer">
        <form onSubmit={submitTransfer} className="space-y-4">
          <select value={trProjId || String(defaultPid)} onChange={(e) => setTrProjId(e.target.value)} className="input-field">
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code}</option>)}
          </select>
          <select value={matId || String(activeMaterials[0]?.material_id || "")} onChange={(e) => setMatId(e.target.value)} className="input-field">
            {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code} - {m.description}</option>)}
          </select>
          <select value={trFromLoc || String(locations[0]?.location_id || "")} onChange={(e) => setTrFromLoc(e.target.value)} className="input-field">
            {locations.map((l) => <option key={l.location_id} value={l.location_id}>From: {l.location_code} ({l.location_type})</option>)}
          </select>
          <select value={trToLoc || String(locations[1]?.location_id || locations[0]?.location_id || "")} onChange={(e) => setTrToLoc(e.target.value)} className="input-field">
            {locations.map((l) => <option key={l.location_id} value={l.location_id}>To: {l.location_code} ({l.location_type})</option>)}
          </select>
          <input type="number" step="any" value={trQty} onChange={(e) => setTrQty(e.target.value)} placeholder="Transfer Qty" className="input-field tabular-nums" />
          <button className="btn-primary w-full py-2.5">Dispatch & Accept Transfer</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "issue"} onClose={() => setDrawer(null)} title="Issue Materials to Approved Work Order">
        <form onSubmit={issueToWo} className="space-y-4">
          <select value={issWoId || String(workOrders[0]?.work_order_id || "")} onChange={(e) => setIssWoId(e.target.value)} className="input-field">
            {workOrders.map((w) => <option key={w.work_order_id} value={w.work_order_id}>{w.work_order_no} ({w.status})</option>)}
          </select>
          <select value={issLocId || String(locations[0]?.location_id || "")} onChange={(e) => setIssLocId(e.target.value)} className="input-field">
            {locations.map((l) => <option key={l.location_id} value={l.location_id}>{l.location_code} ({l.location_type})</option>)}
          </select>
          <div className="grid grid-cols-2 gap-3">
            <select value={matId || String(activeMaterials[0]?.material_id || "")} onChange={(e) => setMatId(e.target.value)} className="input-field">
              {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code}</option>)}
            </select>
            <input type="number" step="any" value={issQty} onChange={(e) => setIssQty(e.target.value)} placeholder="Issue Qty" className="input-field tabular-nums" />
          </div>
          <button className="btn-copper w-full py-2.5">Issue to Work Order</button>
        </form>
      </Drawer>
    </div>
  );
}

export function Stage4Execution({
  currentUser,
  selectedProjectId,
  projects,
  activities,
  workOrders,
  employees,
  assignments,
  dailyProgress,
  inspections,
  onRefresh,
  notify,
}: Stage34Props) {
  const [drawer, setDrawer] = useState<null | "wo" | "assign" | "progress" | "resubmit">(null);
  const [resubmitTarget, setResubmitTarget] = useState<any>(null);
  const defaultPid = selectedProjectId || projects[0]?.project_id || "";
  const activeEmployees = employees.filter((emp) => emp.status !== "INACTIVE");

  const [projId, setProjId] = useState<string>("");
  const [actId, setActId] = useState<string>("");
  const [woNo, setWoNo] = useState(`WO-${Date.now().toString().slice(-4)}`);
  const [woDesc, setWoDesc] = useState("Substructure Rebar & Formwork");
  const [woQty, setWoQty] = useState("1000");
  const [woMode, setWoMode] = useState("UNIT_RATE");

  const [assnEmpId, setAssnEmpId] = useState<string>("");
  const [assnWoId, setAssnWoId] = useState<string>("");
  const [assnEquip, setAssnEquip] = useState("Tower Crane TC-01");
  const [assnStart, setAssnStart] = useState("2026-12-10T08:00");
  const [assnEnd, setAssnEnd] = useState("2026-12-10T17:00");

  const [dpWoId, setDpWoId] = useState<string>("");
  const [dpShift, setDpShift] = useState("DAY_SHIFT");
  const [dpQty, setDpQty] = useState("250");
  const [dpLabCost, setDpLabCost] = useState("650");
  const [dpEqCost, setDpEqCost] = useState("400");
  const [dpDelay, setDpDelay] = useState("");
  const [dpEvidence, setDpEvidence] = useState("");
  const [uploadingEvidence, setUploadingEvidence] = useState(false);
  const [dpFileKey, setDpFileKey] = useState(0);
  const dpDrawerGenRef = useRef(0);
  const dpUploadSeqRef = useRef(0);
  const dpContextRef = useRef("");

  const canCreateWo = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "ESTIMATOR_QS", "SITE_ENGINEER"].includes(currentUser.role);
  const canApproveWo = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER"].includes(currentUser.role);
  const canLogSite = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "SITE_ENGINEER", "SITE_SUPERVISOR"].includes(currentUser.role);
  const canInspect = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER", "SITE_SUPERVISOR", "QA_QC_INSPECTOR"].includes(currentUser.role);
  const canOverrideSod = ["ADMIN", "MANAGEMENT_APPROVER"].includes(currentUser.role);

  const effWoProjId = Number(projId || defaultPid || 0);
  const projectActivities = activities.filter((a) => a.project_id === effWoProjId);
  const effActId =
    actId && projectActivities.some((a) => String(a.activity_id) === actId)
      ? actId
      : String(projectActivities[0]?.activity_id || "");

  const targetDpWo =
    drawer === "resubmit" && resubmitTarget
      ? workOrders.find((w) => w.work_order_id === resubmitTarget.work_order_id)
      : workOrders.find((w) => w.work_order_id === Number(dpWoId || workOrders[0]?.work_order_id));
  const effDpPid = targetDpWo?.project_id || Number(defaultPid || 0);
  const dpTargetKey =
    drawer === "resubmit" && resubmitTarget
      ? `resubmit:${resubmitTarget.progress_id}`
      : drawer === "progress"
        ? `progress:${targetDpWo?.work_order_id || ""}`
        : "closed";
  const currentDpContext = `${dpTargetKey}:${effDpPid}`;
  dpContextRef.current = currentDpContext;
  const prevDpContextRef = useRef(currentDpContext);

  useEffect(() => {
    if (prevDpContextRef.current === currentDpContext) return;
    const prevWasOpen = !prevDpContextRef.current.startsWith("closed:");
    prevDpContextRef.current = currentDpContext;
    if (prevWasOpen) {
      dpUploadSeqRef.current += 1;
      setUploadingEvidence(false);
      setDpEvidence("");
      setDpFileKey((k) => k + 1);
    }
  }, [currentDpContext]);

  function resetDpUploadState(nextEvidence = "") {
    dpUploadSeqRef.current += 1;
    setUploadingEvidence(false);
    setDpEvidence(nextEvidence);
    setDpFileKey((k) => k + 1);
  }

  function openProgressDrawer(target?: any) {
    dpDrawerGenRef.current += 1;
    if (target) {
      setResubmitTarget(target);
      setDpQty(String(target.output_qty));
      resetDpUploadState(target.evidence_ref || "");
      setDrawer("resubmit");
    } else {
      setResubmitTarget(null);
      resetDpUploadState("");
      setDrawer("progress");
    }
  }

  function closeProgressDrawer() {
    dpDrawerGenRef.current += 1;
    setResubmitTarget(null);
    resetDpUploadState("");
    setDrawer(null);
  }

  async function handleEvidenceUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    if (!effDpPid) return notify("Select a Work Order or Project first.", true);
    const capturedContext = currentDpContext;
    const reqId = ++dpUploadSeqRef.current;
    setUploadingEvidence(true);
    try {
      const uploaded = await apiUploadFile(effDpPid, "DAILY_PROGRESS", file);
      if (reqId !== dpUploadSeqRef.current || dpContextRef.current !== capturedContext) return;
      setDpEvidence(uploaded.url);
      notify(`Uploaded ${uploaded.original_filename}.`);
    } catch (err: any) {
      if (reqId === dpUploadSeqRef.current && dpContextRef.current === capturedContext) {
        notify(err.message, true);
      }
    } finally {
      if (reqId === dpUploadSeqRef.current) {
        setUploadingEvidence(false);
      }
    }
  }

  async function createWo(e: React.FormEvent) {
    e.preventDefault();
    const pid = effWoProjId;
    const selectedAct = projectActivities.find((a) => a.activity_id === Number(effActId));
    if (!pid || !selectedAct) return notify("Project and a WBS Activity for that project are required.", true);
    try {
      await apiFetch("/api/v1/stage34/work-orders", {
        method: "POST",
        body: JSON.stringify({
          project_id: pid,
          activity_id: selectedAct.activity_id,
          work_order_no: woNo,
          description: woDesc,
          planned_qty: Number(woQty),
          uom: "Kg",
          measurement_mode: woMode,
        }),
      });
      setWoNo(`WO-${Date.now().toString().slice(-4)}`);
      setActId("");
      setDrawer(null);
      notify("Work Order created.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function approveWo(id: number) {
    try {
      await apiFetch(`/api/v1/stage34/work-orders/${id}/approve`, { method: "POST" });
      notify(`Work Order #${id} approved.`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function assignResource(e: React.FormEvent) {
    e.preventDefault();
    const wo = workOrders.find((w) => w.work_order_id === Number(assnWoId || workOrders[0]?.work_order_id));
    const empId = Number(assnEmpId || activeEmployees[0]?.employee_id);
    if (!wo || !empId) return notify("Select an Employee and Work Order", true);
    try {
      await apiFetch("/api/v1/stage34/assignments", {
        method: "POST",
        body: JSON.stringify({
          employee_id: empId,
          project_id: wo.project_id,
          work_order_id: wo.work_order_id,
          equipment_name: assnEquip || null,
          start_at_utc: assnStart,
          end_at_utc: assnEnd,
          planned_hours: 8,
        }),
      });
      setDrawer(null);
      notify("Resource assigned (no schedule overlap).");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function submitProgress(e: React.FormEvent) {
    e.preventDefault();
    if (uploadingEvidence) return notify("Wait for the site evidence upload to finish.", true);
    const submitGen = dpDrawerGenRef.current;
    const submitMode = drawer;
    const submitTarget = resubmitTarget;
    try {
      if (submitMode === "resubmit" && submitTarget) {
        await apiFetch(
          `/api/v1/stage34/daily-progress/${submitTarget.progress_id}/resubmit?output_qty=${Number(dpQty)}&evidence_ref=${encodeURIComponent(dpEvidence || "Corrected-QC")}`,
          { method: "POST" }
        );
        notify(`Daily Progress #${submitTarget.progress_id} corrected & resubmitted for Supervisor Inspection.`);
      } else {
        const targetWo = Number(dpWoId || workOrders[0]?.work_order_id);
        if (!targetWo) return notify("Create & approve a Work Order first.", true);
        await apiFetch("/api/v1/stage34/daily-progress", {
          method: "POST",
          body: JSON.stringify({
            work_order_id: targetWo,
            shift_id: dpShift,
            work_date: new Date().toISOString().slice(0, 10),
            output_qty: Number(dpQty),
            labour_hours: 16,
            labour_cost: Number(dpLabCost),
            equipment_hours: 4,
            equipment_cost: Number(dpEqCost),
            delay_reason: dpDelay || null,
            evidence_ref: dpEvidence || null,
          }),
        });
        notify("Daily Progress submitted for Supervisor Inspection.");
      }
      if (dpDrawerGenRef.current === submitGen) {
        setDrawer(null);
        setResubmitTarget(null);
        resetDpUploadState("");
      }
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function inspect(dp: any, result: string) {
    try {
      await apiFetch("/api/v1/stage34/inspections", {
        method: "POST",
        body: JSON.stringify({ work_order_id: dp.work_order_id, progress_id: dp.progress_id, result }),
      });
      notify(`Supervisor Inspection recorded: ${result}`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile label="Work Orders" value={workOrders.length} />
        <StatTile label="Resource Assignments" value={assignments.length} accent="copper" />
        <StatTile label="Supervisor Inspections" value={inspections.length} accent="forest" />
        <StatTile label="Open NCR / Rework" value={dailyProgress.filter((d) => d.status === "NCR_REWORK").length} accent="crimson" />
      </div>

      <SectionCard
        title="Construction Work Orders"
        subtitle="Accepted output updates ONLY after Supervisor Inspection passes"
        actions={
          <>
            {canLogSite && <button onClick={() => setDrawer("assign")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Assign Crew / Equip</button>}
            {canCreateWo && <button onClick={() => setDrawer("wo")} className="btn-copper"><Plus className="w-3.5 h-3.5" /> New Work Order</button>}
          </>
        }
      >
        {workOrders.length === 0 ? <EmptyState text="No work orders created yet." /> : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm text-left">
              <thead className="bg-[#FAF8F4] text-[#5D6470] border-b border-[#E4DED3] text-xs uppercase tracking-wider">
                <tr>
                  <th className="py-2.5 px-3">Work Order</th>
                  <th className="py-2.5 px-3">Mode</th>
                  <th className="py-2.5 px-3">Accepted Progress</th>
                  <th className="py-2.5 px-3">Status</th>
                  <th className="py-2.5 px-3">Action</th>
                </tr>
              </thead>
              <tbody>
                {workOrders.map((w) => {
                  const pct = Number(w.planned_qty) > 0 ? Math.min(100, Math.round((Number(w.accepted_qty) / Number(w.planned_qty)) * 100)) : 0;
                  const selfCreated = w.created_by_id === currentUser.user_id && !canOverrideSod;
                  return (
                    <tr key={w.work_order_id} className="border-b border-[#EFEAE0] last:border-0">
                      <td className="py-2.5 px-3">
                        <div className="font-mono text-xs font-semibold">{w.work_order_no}</div>
                        <div className="text-xs text-[#5D6470]">{w.description}</div>
                      </td>
                      <td className="py-2.5 px-3 text-xs">{w.measurement_mode}</td>
                      <td className="py-2.5 px-3 w-48">
                        <div className="flex justify-between text-xs tabular-nums mb-1">
                          <span>{w.accepted_qty} / {w.planned_qty} {w.uom}</span>
                          <span className="font-semibold">{pct}%</span>
                        </div>
                        <div className="w-full h-1.5 bg-[#EDE8DF] rounded-full overflow-hidden">
                          <div className="h-full bg-[#175C47]" style={{ width: `${pct}%` }} />
                        </div>
                      </td>
                      <td className="py-2.5 px-3"><StatusBadge status={w.status} /></td>
                      <td className="py-2.5 px-3">
                        {w.status === "DRAFT" && canApproveWo && (
                          selfCreated ? (
                            <span className="text-[11px] text-[#9A5B13]">Awaiting Peer Review</span>
                          ) : (
                            <button onClick={() => approveWo(w.work_order_id)} className="px-2.5 py-1 bg-[#175C47] text-white rounded text-xs font-medium">Approve WO</button>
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

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SectionCard
          title="Daily Progress & Supervisor Inspections"
          subtitle="NCR / Rework items can be corrected & resubmitted with photo evidence"
          actions={canLogSite && <button onClick={() => openProgressDrawer()} className="btn-primary"><Plus className="w-3.5 h-3.5" /> Submit Daily Progress</button>}
        >
          {dailyProgress.length === 0 ? <EmptyState text="No daily progress logged yet." /> : (
            <div className="space-y-2">
              {dailyProgress.map((dp) => (
                <div key={dp.progress_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] gap-2">
                  <div>
                    <div className="text-sm font-semibold">Progress #{dp.progress_id} · WO #{dp.work_order_id} ({dp.output_qty} output)</div>
                    <div className="text-xs text-[#6A717D] tabular-nums">
                      {dp.work_date} · {dp.shift_id} · Labour {fmtAED(dp.labour_cost)} · Equip {fmtAED(dp.equipment_cost)}
                      {dp.delay_reason ? ` · Delay: ${dp.delay_reason}` : ""}
                    </div>
                    {dp.evidence_ref && (
                      <button onClick={() => openAttachment(dp.evidence_ref).catch((err) => notify(err.message, true))} className="inline-flex items-center gap-1 text-xs text-[#C26D2D] hover:underline mt-0.5">
                        <Paperclip className="w-3 h-3" /> Evidence
                      </button>
                    )}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge status={dp.status} />
                    {dp.status === "SUBMITTED" && canInspect && (
                      <>
                        <button onClick={() => inspect(dp, "ACCEPTED")} className="px-2 py-1 bg-[#175C47] text-white rounded text-xs">Accept</button>
                        <button onClick={() => inspect(dp, "NCR_REWORK")} className="px-2 py-1 bg-[#B42318] text-white rounded text-xs">NCR</button>
                        <button onClick={() => inspect(dp, "STANDBY")} className="px-2 py-1 bg-[#9A5B13] text-white rounded text-xs">Standby</button>
                      </>
                    )}
                    {dp.status === "NCR_REWORK" && canLogSite && (
                      <button
                        onClick={() => openProgressDrawer(dp)}
                        className="px-2 py-1 bg-[#C26D2D] text-white rounded text-xs font-medium"
                      >
                        Correct & Resubmit
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard title="Resource Assignments (Overlap Guard)" subtitle="Crew & equipment scheduled without double-booking">
          {assignments.length === 0 ? <EmptyState text="No crew assignments planned yet." /> : (
            <div className="space-y-2">
              {assignments.map((a) => {
                const emp = employees.find((e) => e.employee_id === a.employee_id);
                return (
                  <div key={a.assignment_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4]">
                    <div>
                      <div className="text-sm font-semibold">{emp ? `${emp.full_name} (${emp.trade})` : `Emp #${a.employee_id}`}</div>
                      <div className="text-xs text-[#6A717D]">WO #{a.work_order_id} {a.equipment_name ? `· ${a.equipment_name}` : ""} · {a.start_at_utc}</div>
                    </div>
                    <StatusBadge status={a.status} />
                  </div>
                );
              })}
            </div>
          )}
        </SectionCard>
      </div>

      <Drawer open={drawer === "wo"} onClose={() => setDrawer(null)} title="Create Construction Work Order">
        <form onSubmit={createWo} className="space-y-4">
          <select
            value={projId || String(defaultPid)}
            onChange={(e) => {
              setProjId(e.target.value);
              setActId("");
            }}
            className="input-field"
          >
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name}</option>)}
          </select>
          <select value={effActId} onChange={(e) => setActId(e.target.value)} className="input-field">
            {projectActivities.length === 0 ? (
              <option value="">No WBS activities for selected project</option>
            ) : (
              projectActivities.map((a) => <option key={a.activity_id} value={a.activity_id}>{a.activity_code} - {a.name}</option>)
            )}
          </select>
          <div className="grid grid-cols-2 gap-3">
            <input required value={woNo} onChange={(e) => setWoNo(e.target.value)} placeholder="Work Order No" className="input-field font-mono" />
            <select value={woMode} onChange={(e) => setWoMode(e.target.value)} className="input-field">
              <option value="UNIT_RATE">Unit Rate</option>
              <option value="LUMP_SUM">Lump Sum</option>
              <option value="MILESTONE">Milestone</option>
              <option value="TIME_AND_MATERIAL">Time & Material</option>
            </select>
          </div>
          <input required value={woDesc} onChange={(e) => setWoDesc(e.target.value)} placeholder="Work Package Description" className="input-field" />
          <input type="number" step="any" value={woQty} onChange={(e) => setWoQty(e.target.value)} placeholder="Planned Qty" className="input-field tabular-nums" />
          <button className="btn-copper w-full py-2.5">Create Work Order</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "assign"} onClose={() => setDrawer(null)} title="Plan Crew & Equipment Assignment">
        <form onSubmit={assignResource} className="space-y-4">
          <select value={assnEmpId || String(activeEmployees[0]?.employee_id || "")} onChange={(e) => setAssnEmpId(e.target.value)} className="input-field">
            {activeEmployees.map((emp) => <option key={emp.employee_id} value={emp.employee_id}>{emp.full_name} ({emp.trade})</option>)}
          </select>
          <select value={assnWoId || String(workOrders[0]?.work_order_id || "")} onChange={(e) => setAssnWoId(e.target.value)} className="input-field">
            {workOrders.map((w) => <option key={w.work_order_id} value={w.work_order_id}>{w.work_order_no}</option>)}
          </select>
          <input value={assnEquip} onChange={(e) => setAssnEquip(e.target.value)} placeholder="Assigned Equipment (optional)" className="input-field" />
          <div className="grid grid-cols-2 gap-3">
            <input type="datetime-local" value={assnStart} onChange={(e) => setAssnStart(e.target.value)} className="input-field" />
            <input type="datetime-local" value={assnEnd} onChange={(e) => setAssnEnd(e.target.value)} className="input-field" />
          </div>
          <button className="btn-primary w-full py-2.5">Confirm Assignment</button>
        </form>
      </Drawer>

      <Drawer
        open={drawer === "progress" || drawer === "resubmit"}
        onClose={closeProgressDrawer}
        title={drawer === "resubmit" ? `Correct & Resubmit Progress #${resubmitTarget?.progress_id}` : "Submit Daily Progress"}
      >
        <form onSubmit={submitProgress} className="space-y-4">
          {drawer !== "resubmit" && (
            <>
              <select
                value={dpWoId || String(workOrders[0]?.work_order_id || "")}
                onChange={(e) => {
                  setDpWoId(e.target.value);
                  resetDpUploadState("");
                }}
                className="input-field"
              >
                {workOrders.map((w) => <option key={w.work_order_id} value={w.work_order_id}>{w.work_order_no} ({w.status})</option>)}
              </select>
              <select value={dpShift} onChange={(e) => setDpShift(e.target.value)} className="input-field">
                <option value="DAY_SHIFT">Day Shift</option>
                <option value="NIGHT_SHIFT">Night Shift</option>
                <option value="EXTENDED_SHIFT">Extended Shift</option>
              </select>
            </>
          )}
          <input type="number" step="any" value={dpQty} onChange={(e) => setDpQty(e.target.value)} placeholder="Executed Output Qty" className="input-field tabular-nums" />
          {drawer !== "resubmit" && (
            <div className="grid grid-cols-2 gap-3">
              <input type="number" step="any" value={dpLabCost} onChange={(e) => setDpLabCost(e.target.value)} placeholder="Labour Cost (AED)" className="input-field tabular-nums" />
              <input type="number" step="any" value={dpEqCost} onChange={(e) => setDpEqCost(e.target.value)} placeholder="Equipment Cost (AED)" className="input-field tabular-nums" />
            </div>
          )}
          <div className="p-3 rounded-xl bg-[#FAF8F4] border border-[#E4DED3] space-y-2">
            <label className="block text-xs font-semibold text-[#5D6470]">Upload Site Evidence / Photo (JPEG, PNG, WebP, PDF · Max 10 MB)</label>
            <input key={dpFileKey} type="file" accept=".jpg,.jpeg,.png,.webp,.pdf" onChange={handleEvidenceUpload} className="block w-full text-xs text-[#5D6470]" />
            {uploadingEvidence && <div className="text-xs text-[#C26D2D]">Uploading securely...</div>}
            <input value={dpEvidence} onChange={(e) => setDpEvidence(e.target.value)} placeholder="Evidence Ref / File URL" className="input-field text-xs font-mono" />
          </div>
          {drawer !== "resubmit" && (
            <input value={dpDelay} onChange={(e) => setDpDelay(e.target.value)} placeholder="Delay / Standby Reason (if any)" className="input-field" />
          )}
          <button disabled={uploadingEvidence} className="btn-copper w-full py-2.5 disabled:opacity-50">
            {uploadingEvidence
              ? "Uploading Attachment..."
              : drawer === "resubmit"
                ? "Resubmit Corrected Output"
                : "Submit Daily Progress"}
          </button>
        </form>
      </Drawer>
    </div>
  );
}
