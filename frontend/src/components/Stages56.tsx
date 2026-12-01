"use client";

import React, { useId, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { apiFetch, fmtAED, SessionUser } from "@/lib/api";
import { Drawer, EmptyState, SectionCard, StatTile, StatusBadge } from "@/components/ui";

/* eslint-disable @typescript-eslint/no-explicit-any */
interface Stage5Props {
  currentUser: SessionUser;
  selectedProjectId: number | null;
  projects: any[];
  materials: any[];
  suppliers: any[];
  lpos: any[];
  grns: any[];
  reconciliations: any[];
  subcontracts: any[];
  subCerts: any[];
  supplierInvoices: any[];
  clientIpcs: any[];
  payments: any[];
  onRefresh: () => void;
  notify: (msg: string, isErr?: boolean) => void;
}

export function Stage5Finance({
  currentUser,
  selectedProjectId,
  projects,
  materials,
  suppliers,
  lpos,
  grns,
  reconciliations,
  subcontracts,
  subCerts,
  supplierInvoices,
  clientIpcs,
  payments,
  onRefresh,
  notify,
}: Stage5Props) {
  const [drawer, setDrawer] = useState<
    null | "recon" | "variance_approve" | "invoice" | "ipc" | "ipc_query" | "ipc_resubmit" | "subcontract" | "cert" | "payment"
  >(null);
  const [ipcResubmitTarget, setIpcResubmitTarget] = useState<any>(null);
  const [varianceTarget, setVarianceTarget] = useState<any>(null);
  const [varianceNotes, setVarianceNotes] = useState("");
  const [ipcQueryTarget, setIpcQueryTarget] = useState<any>(null);
  const [ipcQueryReason, setIpcQueryReason] = useState("");
  const reconIdPrefix = useId();
  const financeDrawerGenRef = useRef(0);
  const defaultPid = selectedProjectId || projects[0]?.project_id || "";

  const [projId, setProjId] = useState<string>("");
  const [matId, setMatId] = useState<string>("");
  const [issuedQty, setIssuedQty] = useState("200");
  const [consumedQty, setConsumedQty] = useState("185");
  const [returnedQty, setReturnedQty] = useState("0");
  const [wasteQty, setWasteQty] = useState("5");
  const [damageQty, setDamageQty] = useState("0");

  const [ipcNo, setIpcNo] = useState(`IPC-${Date.now().toString().slice(-4)}`);
  const [grossClaim, setGrossClaim] = useState("150000");
  const [advRec, setAdvRec] = useState("15000");

  const [subSupId, setSubSupId] = useState<string>("");
  const [subNo, setSubNo] = useState(`SUB-${Date.now().toString().slice(-4)}`);
  const [subScope, setSubScope] = useState("MEP First Fix Works");
  const [subVal, setSubVal] = useState("250000");

  const [certSubId, setCertSubId] = useState<string>("");
  const [certNo, setCertNo] = useState(`SC-${Date.now().toString().slice(-3)}`);
  const [certGross, setCertGross] = useState("50000");

  const [invPoId, setInvPoId] = useState<string>("");
  const [invGrnId, setInvGrnId] = useState<string>("");
  const [invNo, setInvNo] = useState(`PINV-${Date.now().toString().slice(-4)}`);
  const [invAmt, setInvAmt] = useState("2900");

  const [payInvId, setPayInvId] = useState<string>("0");
  const [paySupId, setPaySupId] = useState<string>("");
  const [payMethod, setPayMethod] = useState("PDC_CHEQUE");
  const [payPdcStatus, setPayPdcStatus] = useState("ISSUED_PENDING");
  const [payAmt, setPayAmt] = useState("3045");

  const effInvPoId = Number(invPoId || lpos[0]?.po_id || 0);
  const eligibleGrns = grns.filter((g) => g.po_id === effInvPoId && g.status !== "REJECTED_QUARANTINED");
  const effInvGrnId =
    invGrnId && eligibleGrns.some((g) => String(g.grn_id) === invGrnId)
      ? invGrnId
      : String(eligibleGrns[0]?.grn_id || "");

  const canFinance = ["ADMIN", "MANAGEMENT_APPROVER", "FINANCE"].includes(currentUser.role);
  const canCertifyIpc = ["ADMIN", "MANAGEMENT_APPROVER", "FINANCE", "PROJECT_MANAGER"].includes(currentUser.role);
  const canCreateIpcSub = ["ADMIN", "MANAGEMENT_APPROVER", "FINANCE", "PROJECT_MANAGER", "ESTIMATOR_QS"].includes(currentUser.role);
  const canApproveVariance = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER"].includes(currentUser.role);
  const activeMaterials = materials.filter((m) => m.status !== "INACTIVE");
  const activeSuppliers = suppliers.filter((s) => s.approval_status !== "INACTIVE");

  async function postRecon(e: React.FormEvent) {
    e.preventDefault();
    const pid = Number(projId || defaultPid);
    const mid = Number(matId || activeMaterials[0]?.material_id);
    if (!pid || !mid) return notify("Project and Material required.", true);
    try {
      await apiFetch("/api/v1/stage56/reconciliations", {
        method: "POST",
        body: JSON.stringify({
          project_id: pid,
          material_id: mid,
          issued_qty: Number(issuedQty),
          consumed_qty: Number(consumedQty),
          returned_qty: Number(returnedQty || 0),
          waste_qty: Number(wasteQty || 0),
          damage_qty: Number(damageQty || 0),
        }),
      });
      setDrawer(null);
      notify("Material reconciliation recorded.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function approveVariance(e: React.FormEvent) {
    e.preventDefault();
    const submitGen = financeDrawerGenRef.current;
    const targetRec = varianceTarget;
    const cleanNotes = varianceNotes.trim();
    if (!targetRec || !cleanNotes) return notify("Approval investigation note is required.", true);
    try {
      await apiFetch(
        `/api/v1/stage56/reconciliations/${targetRec.reconciliation_id}/approve-variance?notes=${encodeURIComponent(cleanNotes)}`,
        { method: "POST" }
      );
      if (financeDrawerGenRef.current === submitGen) {
        setDrawer(null);
        setVarianceTarget(null);
        setVarianceNotes("");
      }
      notify("Variance approved & posted separately.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function submitIpc(e: React.FormEvent) {
    e.preventDefault();
    const pid = Number(projId || defaultPid);
    try {
      if (drawer === "ipc_resubmit" && ipcResubmitTarget) {
        await apiFetch(`/api/v1/stage56/client-ipcs/${ipcResubmitTarget.ipc_id}/resubmit?gross_claim=${Number(grossClaim)}`, {
          method: "POST",
        });
        notify(`Client IPC ${ipcResubmitTarget.ipc_no} corrected & resubmitted.`);
      } else {
        if (!pid) return notify("Select a Project first.", true);
        await apiFetch("/api/v1/stage56/client-ipcs", {
          method: "POST",
          body: JSON.stringify({
            project_id: pid,
            ipc_no: ipcNo,
            valuation_date: new Date().toISOString().slice(0, 10),
            gross_claim: Number(grossClaim),
            advance_recovery: Number(advRec),
          }),
        });
        setIpcNo(`IPC-${Date.now().toString().slice(-4)}`);
        notify("Client IPC submitted for certification.");
      }
      setDrawer(null);
      setIpcResubmitTarget(null);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function decideIpc(id: number, decision: string, queryReason?: string): Promise<boolean> {
    try {
      await apiFetch(`/api/v1/stage56/client-ipcs/${id}/decision`, {
        method: "POST",
        body: JSON.stringify({
          decision,
          query_reason: decision === "QUERY_REJECTED" ? queryReason || null : null,
        }),
      });
      notify(`Client IPC #${id} -> ${decision}.`);
      onRefresh();
      return true;
    } catch (err: any) {
      notify(err.message, true);
      return false;
    }
  }

  async function submitIpcQuery(e: React.FormEvent) {
    e.preventDefault();
    const submitGen = financeDrawerGenRef.current;
    const targetIpc = ipcQueryTarget;
    const cleanReason = ipcQueryReason.trim();
    if (!targetIpc || !cleanReason) return notify("Enter a query reason.", true);
    const ok = await decideIpc(targetIpc.ipc_id, "QUERY_REJECTED", cleanReason);
    if (!ok) return;
    if (financeDrawerGenRef.current === submitGen) {
      setDrawer(null);
      setIpcQueryTarget(null);
      setIpcQueryReason("");
    }
  }

  async function collectIpcCash(ipc: any) {
    try {
      await apiFetch("/api/v1/stage56/payments", {
        method: "POST",
        body: JSON.stringify({
          ipc_id: ipc.ipc_id,
          pay_no: `RCPT-${Date.now().toString().slice(-5)}`,
          direction: "INCOMING",
          payment_method: "BANK_TRANSFER",
          pdc_clearance_status: "CLEARED",
          amount: Number(ipc.net_receivable),
        }),
      });
      notify(`Client receipt recorded for ${ipc.ipc_no}.`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function submitOutgoingPayment(e: React.FormEvent) {
    e.preventDefault();
    const isInvoiceLinked = payInvId !== "0";
    const inv = isInvoiceLinked ? supplierInvoices.find((i) => i.invoice_id === Number(payInvId)) : null;
    const resolvedSupplier = isInvoiceLinked
      ? suppliers.find((s) => s.supplier_id === inv?.supplier_id)
      : suppliers.find((s) => s.supplier_id === Number(paySupId));

    if (isInvoiceLinked && (!inv || !resolvedSupplier)) {
      return notify("Linked invoice supplier could not be resolved.", true);
    }
    if (!isInvoiceLinked && !resolvedSupplier) {
      return notify("Select a Supplier for general supplier payment.", true);
    }

    try {
      await apiFetch("/api/v1/stage56/payments", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: resolvedSupplier.supplier_id,
          invoice_id: inv ? inv.invoice_id : null,
          pay_no: `PAY-${Date.now().toString().slice(-5)}`,
          direction: "OUTGOING",
          payment_method: payMethod,
          pdc_clearance_status: payMethod === "PDC_CHEQUE" ? payPdcStatus : "CLEARED",
          amount: Number(payAmt),
        }),
      });
      setPaySupId("");
      setDrawer(null);
      notify("Outgoing payment voucher recorded.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function clearPdc(paymentId: number) {
    try {
      await apiFetch(`/api/v1/stage56/payments/${paymentId}/clear-pdc?status=CLEARED`, { method: "POST" });
      notify(`PDC Payment #${paymentId} marked CLEARED.`);
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function createSubcontract(e: React.FormEvent) {
    e.preventDefault();
    const pid = Number(projId || defaultPid);
    const sid = Number(subSupId || activeSuppliers.find((s) => s.is_subcontractor)?.supplier_id || activeSuppliers[0]?.supplier_id);
    if (!pid || !sid) return notify("Project and Subcontractor required.", true);
    try {
      await apiFetch("/api/v1/stage56/subcontracts", {
        method: "POST",
        body: JSON.stringify({
          project_id: pid,
          supplier_id: sid,
          contract_no: subNo,
          scope_description: subScope,
          contract_value: Number(subVal),
          retention_pct: 10,
        }),
      });
      setSubNo(`SUB-${Date.now().toString().slice(-4)}`);
      setDrawer(null);
      notify("Subcontract created.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function createCert(e: React.FormEvent) {
    e.preventDefault();
    const scId = Number(certSubId || subcontracts[0]?.subcontract_id);
    if (!scId) return notify("Select a Subcontract first.", true);
    try {
      await apiFetch("/api/v1/stage56/subcontract-certificates", {
        method: "POST",
        body: JSON.stringify({
          subcontract_id: scId,
          certificate_no: certNo,
          gross_value: Number(certGross),
          deductions: 0,
        }),
      });
      setCertNo(`SC-${Date.now().toString().slice(-3)}`);
      setDrawer(null);
      notify("Subcontract Certificate certified with retention withheld.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function postSupplierInvoice(e: React.FormEvent) {
    e.preventDefault();
    const po = lpos.find((p) => p.po_id === effInvPoId);
    const matchedGrn = eligibleGrns.find((g) => g.grn_id === Number(effInvGrnId));
    if (!effInvPoId || !po) return notify("LPO required for 3-Way Match.", true);
    if (!matchedGrn) return notify("Select an eligible accepted GRN linked to this LPO.", true);
    try {
      await apiFetch("/api/v1/stage56/supplier-invoices", {
        method: "POST",
        body: JSON.stringify({
          supplier_id: po.supplier_id,
          po_id: effInvPoId,
          grn_id: matchedGrn.grn_id,
          invoice_no: invNo,
          invoice_date: new Date().toISOString().slice(0, 10),
          subtotal_ex_vat: Number(invAmt),
          is_stock_invoice: true,
        }),
      });
      setInvNo(`PINV-${Date.now().toString().slice(-4)}`);
      setInvGrnId("");
      setDrawer(null);
      notify("3-Way Match passed! Supplier Invoice posted.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <StatTile label="Client IPCs" value={clientIpcs.length} accent="forest" />
        <StatTile label="Subcontract Certs" value={subCerts.length} accent="copper" />
        <StatTile label="3-Way Matched Invoices" value={supplierInvoices.length} />
        <StatTile label="Pending Variances" value={reconciliations.filter((r) => r.status === "PENDING_INVESTIGATION").length} accent="crimson" />
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
        <SectionCard
          title="Client IPCs (Valuation · Retention · Advance · 5% VAT)"
          subtitle="Supports Query/Reject -> Correct & Resubmit -> Certified -> Cash Receipt"
          actions={canCreateIpcSub && <button onClick={() => { setIpcResubmitTarget(null); setDrawer("ipc"); }} className="btn-copper"><Plus className="w-3.5 h-3.5" /> Prepare IPC</button>}
        >
          {clientIpcs.length === 0 ? <EmptyState text="No Client IPCs submitted yet." /> : (
            <div className="space-y-2">
              {clientIpcs.map((ipc) => (
                <div key={ipc.ipc_id} className="flex flex-wrap items-center justify-between gap-2 border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4]">
                  <div>
                    <div className="font-mono text-xs font-semibold">{ipc.ipc_no} · Proj #{ipc.project_id}</div>
                    <div className="text-xs text-[#5D6470] tabular-nums">
                      Gross {fmtAED(ipc.gross_claim)} · Ret {fmtAED(ipc.retention)} · Receivable <strong>{fmtAED(ipc.net_receivable)}</strong>
                    </div>
                    {ipc.query_reason && <div className="text-xs text-[#B42318]">Query: {ipc.query_reason}</div>}
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge status={ipc.status} />
                    {ipc.status === "SUBMITTED" && canCertifyIpc && (
                      <>
                        <button onClick={() => decideIpc(ipc.ipc_id, "CERTIFIED")} className="px-2 py-1 bg-[#175C47] text-white rounded text-xs">Certify</button>
                        <button
                          onClick={() => {
                            financeDrawerGenRef.current += 1;
                            setIpcQueryTarget(ipc);
                            setIpcQueryReason("");
                            setDrawer("ipc_query");
                          }}
                          className="px-2 py-1 bg-[#B42318] text-white rounded text-xs"
                        >
                          Query
                        </button>
                      </>
                    )}
                    {ipc.status === "QUERY_REJECTED" && canCreateIpcSub && (
                      <button
                        onClick={() => {
                          setIpcResubmitTarget(ipc);
                          setGrossClaim(String(ipc.gross_claim));
                          setDrawer("ipc_resubmit");
                        }}
                        className="px-2 py-1 bg-[#C26D2D] text-white rounded text-xs"
                      >
                        Correct & Resubmit
                      </button>
                    )}
                    {ipc.status === "CERTIFIED" && canFinance && (
                      <button onClick={() => collectIpcCash(ipc)} className="px-2 py-1 bg-[#15191E] text-white rounded text-xs">Record Receipt</button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="Subcontracts & Progress Certificates"
          subtitle="Tracks contract value, retention held & backcharges"
          actions={
            canCreateIpcSub && (
              <>
                <button onClick={() => setDrawer("subcontract")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Subcontract</button>
                <button onClick={() => setDrawer("cert")} className="btn-primary"><Plus className="w-3.5 h-3.5" /> Certify Progress</button>
              </>
            )
          }
        >
          {subCerts.length === 0 && subcontracts.length === 0 ? <EmptyState text="No subcontracts or certificates yet." /> : (
            <div className="space-y-2">
              {subcontracts.map((s) => (
                <div key={`s-${s.subcontract_id}`} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] flex justify-between items-center text-sm">
                  <div>
                    <div className="font-mono text-xs font-semibold">{s.contract_no} · {s.scope_description}</div>
                    <div className="text-xs text-[#6A717D] tabular-nums">Value {fmtAED(s.contract_value)} · Retention {s.retention_pct}%</div>
                  </div>
                  <StatusBadge status={s.status} />
                </div>
              ))}
              {subCerts.map((c) => (
                <div key={`c-${c.certificate_id}`} className="border border-[#E4DED3] rounded-xl p-3 bg-white flex justify-between items-center text-sm">
                  <div>
                    <div className="font-mono text-xs font-semibold">Cert {c.certificate_no} (Sub #{c.subcontract_id})</div>
                    <div className="text-xs text-[#6A717D] tabular-nums">Gross {fmtAED(c.gross_value)} · Ret {fmtAED(c.retention)} · Net <strong>{fmtAED(c.net_value)}</strong></div>
                  </div>
                  <StatusBadge status={c.status} />
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-3 gap-6">
        <SectionCard
          title="Material Reconciliation"
          subtitle="Consumed + Returned + Waste + Damage vs Issued"
          actions={canCreateIpcSub && <button onClick={() => setDrawer("recon")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Reconcile</button>}
        >
          {reconciliations.length === 0 ? <EmptyState text="No reconciliations yet." /> : (
            <div className="space-y-2">
              {reconciliations.map((rec) => (
                <div key={rec.reconciliation_id} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] flex justify-between items-center text-xs gap-2">
                  <div>
                    <div className="font-semibold">Recon #{rec.reconciliation_id} · Var {rec.variance_qty}</div>
                    <div className="text-[#6A717D] tabular-nums">
                      Issued {rec.issued_qty} · Cons {rec.consumed_qty} · Ret {rec.returned_qty ?? 0} · Waste {rec.waste_qty ?? 0} · Dmg {rec.damage_qty ?? 0} · {fmtAED(rec.variance_value)}
                    </div>
                  </div>
                  <div className="flex items-center gap-1.5 shrink-0">
                    <StatusBadge status={rec.status} />
                    {rec.status === "PENDING_INVESTIGATION" && canApproveVariance && (
                      <button
                        onClick={() => {
                          financeDrawerGenRef.current += 1;
                          setVarianceTarget(rec);
                          setVarianceNotes("");
                          setDrawer("variance_approve");
                        }}
                        className="px-2 py-1 bg-[#C26D2D] text-white rounded"
                      >
                        Approve
                      </button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="3-Way Match Invoices"
          subtitle="LPO + Accepted GRN + Invoice"
          actions={(canFinance || currentUser.role === "PROJECT_MANAGER") && <button onClick={() => setDrawer("invoice")} className="btn-secondary"><Plus className="w-3.5 h-3.5" /> Post Invoice</button>}
        >
          {supplierInvoices.length === 0 ? <EmptyState text="No supplier invoices yet." /> : (
            <div className="space-y-2">
              {supplierInvoices.map((inv) => (
                <div key={inv.invoice_id} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] flex justify-between items-center text-xs">
                  <div>
                    <div className="font-mono font-semibold">{inv.invoice_no}</div>
                    <div className="text-[#6A717D] tabular-nums">{fmtAED(inv.total_amount)} (incl. VAT)</div>
                  </div>
                  <StatusBadge status={inv.three_way_match_status} />
                </div>
              ))}
            </div>
          )}
        </SectionCard>

        <SectionCard
          title="Payments & PDC Clearance"
          subtitle="Bank transfers & Post-Dated Cheques"
          actions={canFinance && <button onClick={() => setDrawer("payment")} className="btn-primary"><Plus className="w-3.5 h-3.5" /> Pay / PDC</button>}
        >
          {payments.length === 0 ? <EmptyState text="No payments settled yet." /> : (
            <div className="space-y-2">
              {payments.map((pv) => (
                <div key={pv.payment_id} className="border border-[#E4DED3] rounded-xl p-3 bg-[#FAF8F4] flex justify-between items-center text-xs">
                  <div>
                    <div className="font-mono font-semibold">{pv.pay_no} · {pv.direction}</div>
                    <div className="text-[#6A717D] tabular-nums">{pv.payment_method} · {fmtAED(pv.amount)}</div>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <StatusBadge status={pv.pdc_clearance_status} />
                    {pv.pdc_clearance_status === "ISSUED_PENDING" && canFinance && (
                      <button onClick={() => clearPdc(pv.payment_id)} className="px-2 py-1 bg-[#175C47] text-white rounded">Clear PDC</button>
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </SectionCard>
      </div>

      <Drawer open={drawer === "recon"} onClose={() => setDrawer(null)} title="Reconcile Issued Materials">
        <form onSubmit={postRecon} className="space-y-4">
          <select value={projId || String(defaultPid)} onChange={(e) => setProjId(e.target.value)} className="input-field">
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code}</option>)}
          </select>
          <select value={matId || String(activeMaterials[0]?.material_id || "")} onChange={(e) => setMatId(e.target.value)} className="input-field">
            {activeMaterials.map((m) => <option key={m.material_id} value={m.material_id}>{m.item_code}</option>)}
          </select>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
            <div>
              <label htmlFor={`${reconIdPrefix}-issued`} className="block text-[11px] font-semibold text-[#5D6470] mb-1">Issued</label>
              <input id={`${reconIdPrefix}-issued`} type="number" step="any" required value={issuedQty} onChange={(e) => setIssuedQty(e.target.value)} className="input-field tabular-nums" />
            </div>
            <div>
              <label htmlFor={`${reconIdPrefix}-consumed`} className="block text-[11px] font-semibold text-[#5D6470] mb-1">Consumed</label>
              <input id={`${reconIdPrefix}-consumed`} type="number" step="any" required value={consumedQty} onChange={(e) => setConsumedQty(e.target.value)} className="input-field tabular-nums" />
            </div>
            <div>
              <label htmlFor={`${reconIdPrefix}-returned`} className="block text-[11px] font-semibold text-[#5D6470] mb-1">Returned</label>
              <input id={`${reconIdPrefix}-returned`} type="number" step="any" value={returnedQty} onChange={(e) => setReturnedQty(e.target.value)} className="input-field tabular-nums" />
            </div>
            <div>
              <label htmlFor={`${reconIdPrefix}-waste`} className="block text-[11px] font-semibold text-[#5D6470] mb-1">Waste</label>
              <input id={`${reconIdPrefix}-waste`} type="number" step="any" value={wasteQty} onChange={(e) => setWasteQty(e.target.value)} className="input-field tabular-nums" />
            </div>
            <div>
              <label htmlFor={`${reconIdPrefix}-damaged`} className="block text-[11px] font-semibold text-[#5D6470] mb-1">Damaged</label>
              <input id={`${reconIdPrefix}-damaged`} type="number" step="any" value={damageQty} onChange={(e) => setDamageQty(e.target.value)} className="input-field tabular-nums" />
            </div>
          </div>
          <div className="p-2.5 rounded-xl bg-[#EDE8DF] text-xs font-medium text-[#171A1F] flex justify-between tabular-nums">
            <span>
              Accounted: {(Number(consumedQty || 0) + Number(returnedQty || 0) + Number(wasteQty || 0) + Number(damageQty || 0)).toFixed(2)}
            </span>
            <span>
              Variance vs Issued: {(Number(issuedQty || 0) - (Number(consumedQty || 0) + Number(returnedQty || 0) + Number(wasteQty || 0) + Number(damageQty || 0))).toFixed(2)}
            </span>
          </div>
          <button className="btn-copper w-full py-2.5">Post Reconciliation</button>
        </form>
      </Drawer>

      <Drawer
        open={drawer === "variance_approve"}
        onClose={() => {
          financeDrawerGenRef.current += 1;
          setDrawer(null);
          setVarianceTarget(null);
          setVarianceNotes("");
        }}
        title={`Approve Variance · Recon #${varianceTarget?.reconciliation_id || ""}`}
      >
        <form onSubmit={approveVariance} className="space-y-4">
          <textarea
            required
            value={varianceNotes}
            onChange={(e) => setVarianceNotes(e.target.value)}
            placeholder="Enter variance investigation / approval note"
            className="input-field"
            rows={3}
          />
          <button className="btn-copper w-full py-2.5">Confirm Variance Approval</button>
        </form>
      </Drawer>

      <Drawer
        open={drawer === "ipc_query"}
        onClose={() => {
          financeDrawerGenRef.current += 1;
          setDrawer(null);
          setIpcQueryTarget(null);
          setIpcQueryReason("");
        }}
        title={`Raise Query · ${ipcQueryTarget?.ipc_no || "Client IPC"}`}
      >
        <form onSubmit={submitIpcQuery} className="space-y-4">
          <textarea
            required
            value={ipcQueryReason}
            onChange={(e) => setIpcQueryReason(e.target.value)}
            placeholder="Enter specific measurement or valuation query reason"
            className="input-field"
            rows={3}
          />
          <button className="w-full py-2.5 rounded-xl bg-[#B42318] hover:bg-[#911B12] text-white text-sm font-semibold">
            Submit Query / Reject
          </button>
        </form>
      </Drawer>

      <Drawer open={drawer === "invoice"} onClose={() => setDrawer(null)} title="3-Way Match Supplier Invoice">
        <form onSubmit={postSupplierInvoice} className="space-y-4">
          <select
            value={invPoId || String(lpos[0]?.po_id || "")}
            onChange={(e) => {
              setInvPoId(e.target.value);
              setInvGrnId("");
            }}
            className="input-field"
          >
            {lpos.map((p) => <option key={p.po_id} value={p.po_id}>{p.po_no}</option>)}
          </select>
          <select value={effInvGrnId} onChange={(e) => setInvGrnId(e.target.value)} className="input-field">
            {eligibleGrns.length === 0 ? (
              <option value="">No eligible accepted GRN for selected LPO</option>
            ) : (
              eligibleGrns.map((g) => <option key={g.grn_id} value={g.grn_id}>{g.grn_no} ({g.status})</option>)
            )}
          </select>
          <div className="grid grid-cols-2 gap-3">
            <input required value={invNo} onChange={(e) => setInvNo(e.target.value)} placeholder="Invoice No" className="input-field font-mono" />
            <input type="number" step="any" value={invAmt} onChange={(e) => setInvAmt(e.target.value)} placeholder="Ex-VAT AED" className="input-field tabular-nums" />
          </div>
          <button disabled={eligibleGrns.length === 0} className="btn-copper w-full py-2.5 disabled:opacity-50">Verify 3-Way Match & Post</button>
        </form>
      </Drawer>

      <Drawer
        open={drawer === "ipc" || drawer === "ipc_resubmit"}
        onClose={() => setDrawer(null)}
        title={drawer === "ipc_resubmit" ? `Correct & Resubmit ${ipcResubmitTarget?.ipc_no}` : "Prepare Client IPC"}
      >
        <form onSubmit={submitIpc} className="space-y-4">
          {drawer !== "ipc_resubmit" && (
            <>
              <select value={projId || String(defaultPid)} onChange={(e) => setProjId(e.target.value)} className="input-field">
                {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code}</option>)}
              </select>
              <input required value={ipcNo} onChange={(e) => setIpcNo(e.target.value)} placeholder="IPC No" className="input-field font-mono" />
            </>
          )}
          <input type="number" step="any" value={grossClaim} onChange={(e) => setGrossClaim(e.target.value)} placeholder="Gross Valuation (AED)" className="input-field tabular-nums" />
          {drawer !== "ipc_resubmit" && (
            <input type="number" step="any" value={advRec} onChange={(e) => setAdvRec(e.target.value)} placeholder="Advance Recovery (AED)" className="input-field tabular-nums" />
          )}
          <button className="btn-copper w-full py-2.5">
            {drawer === "ipc_resubmit" ? "Resubmit Corrected IPC" : "Submit Client IPC"}
          </button>
        </form>
      </Drawer>

      <Drawer open={drawer === "subcontract"} onClose={() => setDrawer(null)} title="Create Subcontract Agreement">
        <form onSubmit={createSubcontract} className="space-y-4">
          <select value={projId || String(defaultPid)} onChange={(e) => setProjId(e.target.value)} className="input-field">
            {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code}</option>)}
          </select>
          <select value={subSupId || String(activeSuppliers.find((s) => s.is_subcontractor)?.supplier_id || activeSuppliers[0]?.supplier_id || "")} onChange={(e) => setSubSupId(e.target.value)} className="input-field">
            {activeSuppliers.map((s) => <option key={s.supplier_id} value={s.supplier_id}>{s.legal_name}</option>)}
          </select>
          <input required value={subNo} onChange={(e) => setSubNo(e.target.value)} placeholder="Contract No" className="input-field font-mono" />
          <input required value={subScope} onChange={(e) => setSubScope(e.target.value)} placeholder="Scope Description" className="input-field" />
          <input type="number" step="any" value={subVal} onChange={(e) => setSubVal(e.target.value)} placeholder="Value (AED)" className="input-field tabular-nums" />
          <button className="btn-primary w-full py-2.5">Save Subcontract</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "cert"} onClose={() => setDrawer(null)} title="Measure Subcontract Progress Certificate">
        <form onSubmit={createCert} className="space-y-4">
          <select value={certSubId || String(subcontracts[0]?.subcontract_id || "")} onChange={(e) => setCertSubId(e.target.value)} className="input-field">
            {subcontracts.map((s) => <option key={s.subcontract_id} value={s.subcontract_id}>{s.contract_no} - {s.scope_description}</option>)}
          </select>
          <input required value={certNo} onChange={(e) => setCertNo(e.target.value)} placeholder="Certificate No" className="input-field font-mono" />
          <input type="number" step="any" value={certGross} onChange={(e) => setCertGross(e.target.value)} placeholder="Gross Value (AED)" className="input-field tabular-nums" />
          <button className="btn-copper w-full py-2.5">Certify Subcontract Payment</button>
        </form>
      </Drawer>

      <Drawer open={drawer === "payment"} onClose={() => setDrawer(null)} title="Issue Supplier / PDC Payment Voucher">
        <form onSubmit={submitOutgoingPayment} className="space-y-4">
          <select
            value={payInvId}
            onChange={(e) => {
              setPayInvId(e.target.value);
              setPaySupId("");
            }}
            className="input-field"
          >
            <option value="0">General Supplier Payment</option>
            {supplierInvoices.map((inv) => <option key={inv.invoice_id} value={inv.invoice_id}>{inv.invoice_no} ({fmtAED(inv.total_amount)})</option>)}
          </select>
          {payInvId === "0" && (
            <select required value={paySupId} onChange={(e) => setPaySupId(e.target.value)} className="input-field">
              <option value="">Select Supplier (Required)</option>
              {activeSuppliers.map((s) => <option key={s.supplier_id} value={s.supplier_id}>{s.legal_name}</option>)}
            </select>
          )}
          <select value={payMethod} onChange={(e) => setPayMethod(e.target.value)} className="input-field">
            <option value="PDC_CHEQUE">PDC Cheque</option>
            <option value="BANK_TRANSFER">Bank Transfer</option>
            <option value="CASH">Cash</option>
          </select>
          {payMethod === "PDC_CHEQUE" && (
            <select value={payPdcStatus} onChange={(e) => setPayPdcStatus(e.target.value)} className="input-field">
              <option value="ISSUED_PENDING">Issued (Pending Clearance)</option>
              <option value="CLEARED">Cleared</option>
            </select>
          )}
          <input type="number" step="any" value={payAmt} onChange={(e) => setPayAmt(e.target.value)} placeholder="Amount (AED)" className="input-field tabular-nums" />
          <button className="btn-copper w-full py-2.5">Issue Payment Voucher</button>
        </form>
      </Drawer>
    </div>
  );
}

const EMPTY_CLOSURE_CHECKS = {
  quality_cleared: false,
  stock_reconciled: false,
  open_po_closed: false,
  final_accounts_settled: false,
  timesheets_approved: false,
  equipment_demobilized: false,
  handover_signed: false,
  mandatory_exceptions_resolved: false,
};

export function Stage6Closure({
  currentUser,
  projects,
  onRefresh,
  notify,
}: {
  currentUser: SessionUser;
  projects: any[];
  onRefresh: () => void;
  notify: (m: string, e?: boolean) => void;
}) {
  const [projId, setProjId] = useState<string>("");
  const [scan, setScan] = useState<any>(null);
  const [scanningProjId, setScanningProjId] = useState<number | null>(null);
  const [draftsByProject, setDraftsByProject] = useState<
    Record<number, { checks: typeof EMPTY_CLOSURE_CHECKS; waiverReason: string }>
  >({});

  const effProjId = Number(projId || projects[0]?.project_id || 0);
  const scanReqByProjRef = useRef<Record<number, number>>({});
  const pendingScanSeqRef = useRef(0);
  const pendingScanOwnerRef = useRef<number | null>(null);
  const latestProjIdRef = useRef(effProjId);
  latestProjIdRef.current = effProjId;

  const activeDraft = (effProjId && draftsByProject[effProjId]) || {
    checks: EMPTY_CLOSURE_CHECKS,
    waiverReason: "",
  };
  const checks = activeDraft.checks;
  const waiverReason = activeDraft.waiverReason;

  function updateProjectDraft(patch: {
    checks?: typeof EMPTY_CLOSURE_CHECKS;
    waiverReason?: string;
  }) {
    if (!effProjId) return;
    setDraftsByProject((prev) => {
      const existing = prev[effProjId] || { checks: EMPTY_CLOSURE_CHECKS, waiverReason: "" };
      return {
        ...prev,
        [effProjId]: {
          checks: patch.checks ?? existing.checks,
          waiverReason: patch.waiverReason ?? existing.waiverReason,
        },
      };
    });
  }

  function invalidateProjectScans(targetProjId: number) {
    scanReqByProjRef.current[targetProjId] = (scanReqByProjRef.current[targetProjId] || 0) + 1;
    setScan((prev: any) =>
      prev && prev.project_id === targetProjId ? { ...prev, stale: true } : prev
    );
  }

  const canClose = ["ADMIN", "MANAGEMENT_APPROVER", "PROJECT_MANAGER"].includes(currentUser.role);
  const canWaiveOrReopen = ["ADMIN", "MANAGEMENT_APPROVER"].includes(currentUser.role);

  async function scanExceptions() {
    if (!effProjId) return notify("Select a project first.", true);
    const targetPid = effProjId;
    const reqId = (scanReqByProjRef.current[targetPid] = (scanReqByProjRef.current[targetPid] || 0) + 1);
    const pendingOwnerId = ++pendingScanSeqRef.current;
    pendingScanOwnerRef.current = pendingOwnerId;
    setScan((prev: any) => (prev ? { ...prev, stale: true } : null));
    setScanningProjId(targetPid);
    try {
      const res: any = await apiFetch(`/api/v1/stage56/closures/${targetPid}/scan`);
      if (reqId !== scanReqByProjRef.current[targetPid] || targetPid !== latestProjIdRef.current) return;
      setScan({ ...res, project_id: targetPid, request_id: reqId, stale: false });
    } catch (err: any) {
      if (reqId === scanReqByProjRef.current[targetPid] && targetPid === latestProjIdRef.current) {
        notify(err.message, true);
      }
    } finally {
      if (pendingScanOwnerRef.current === pendingOwnerId) {
        pendingScanOwnerRef.current = null;
        setScanningProjId(null);
      }
    }
  }

  async function closeProject(e: React.FormEvent) {
    e.preventDefault();
    if (!effProjId) return notify("Select a project first.", true);
    const targetPid = effProjId;
    const draft = draftsByProject[targetPid] || { checks: EMPTY_CLOSURE_CHECKS, waiverReason: "" };
    try {
      await apiFetch("/api/v1/stage56/closures", {
        method: "POST",
        body: JSON.stringify({
          project_id: targetPid,
          closure_date: new Date().toISOString().slice(0, 10),
          ...draft.checks,
          waiver_reason: draft.waiverReason || null,
        }),
      });
      invalidateProjectScans(targetPid);
      setDraftsByProject((prev) => {
        const next = { ...prev };
        delete next[targetPid];
        return next;
      });
      notify("Project CLOSED (Read-Only governance lock activated).");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  async function reopenProject(id: number) {
    try {
      await apiFetch(`/api/v1/stage56/closures/${id}/reopen?reason=Management+controlled+reopen`, { method: "POST" });
      invalidateProjectScans(id);
      notify("Project reopened under controlled management authorization.");
      onRefresh();
    } catch (err: any) {
      notify(err.message, true);
    }
  }

  const visibleScan =
    scan && !scan.stale && scan.project_id === effProjId && scan.request_id === scanReqByProjRef.current[effProjId]
      ? scan
      : null;

  return (
    <div className="grid grid-cols-1 xl:grid-cols-2 gap-6">
      <SectionCard title="Mandatory Project Closure Checklist" subtitle="Validates exceptions before locking project read-only">
        {projects.length === 0 ? <EmptyState text="No assigned projects available." /> : (
          <form onSubmit={closeProject} className="space-y-4">
            <div className="flex gap-2">
              <select
                value={projId || String(projects[0]?.project_id || "")}
                onChange={(e) => setProjId(e.target.value)}
                className="input-field flex-1"
              >
                {projects.map((p) => <option key={p.project_id} value={p.project_id}>{p.project_code} - {p.project_name} ({p.status})</option>)}
              </select>
              <button type="button" onClick={scanExceptions} disabled={scanningProjId === effProjId} className="btn-primary shrink-0 disabled:opacity-50">
                {scanningProjId === effProjId ? "Scanning..." : "Scan Exceptions"}
              </button>
            </div>

            {scanningProjId === effProjId ? (
              <div className="p-3 rounded-xl text-xs border bg-[#FAF8F4] border-[#E4DED3] text-[#5D6470]">
                Scanning project exceptions...
              </div>
            ) : visibleScan ? (
              <div className={`p-3 rounded-xl text-xs border font-medium ${visibleScan.has_exceptions ? "bg-[#FDF3E3] border-[#F5DCB2] text-[#9A5B13]" : "bg-[#E8F5EE] border-[#CBEAD8] text-[#146C43]"}`}>
                Open POs: {visibleScan.open_pos} · Open Work Orders: {visibleScan.open_work_orders} · Open NCRs: {visibleScan.open_ncrs} · Pending Reconciliations: {visibleScan.pending_reconciliations}
              </div>
            ) : null}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2 text-sm">
              {[
                ["quality_cleared", "Quality & NCRs Cleared"],
                ["stock_reconciled", "Site Stock Reconciled"],
                ["open_po_closed", "Open POs Closed"],
                ["final_accounts_settled", "Final Accounts Settled"],
                ["timesheets_approved", "Timesheets Approved"],
                ["equipment_demobilized", "Equipment Demobilized"],
                ["handover_signed", "Handover Signed"],
                ["mandatory_exceptions_resolved", "Mandatory Exceptions Resolved"],
              ].map(([key, label]) => (
                <label key={key} className="flex items-center gap-2.5 border border-[#E4DED3] bg-[#FAF8F4] rounded-xl px-3 py-2.5 cursor-pointer">
                  <input
                    type="checkbox"
                    checked={(checks as any)[key]}
                    onChange={(e) => updateProjectDraft({ checks: { ...checks, [key]: e.target.checked } })}
                    className="accent-[#C26D2D]"
                  />
                  <span>{label}</span>
                </label>
              ))}
            </div>

            {canWaiveOrReopen && (
              <textarea
                value={waiverReason}
                onChange={(e) => updateProjectDraft({ waiverReason: e.target.value })}
                placeholder="Formal Management Waiver Reason (required if exceptions remain)"
                className="input-field"
                rows={2}
              />
            )}
            {canClose && (
              <button className="w-full py-2.5 rounded-xl bg-[#B42318] hover:bg-[#911B12] text-white text-sm font-semibold">
                Approve Closure & Lock Project Read-Only
              </button>
            )}
          </form>
        )}
      </SectionCard>

      <SectionCard title="Project Governance & Controlled Reopening" subtitle="Closed projects reject all mutations until formally reopened">
        {projects.length === 0 ? <EmptyState text="No projects to display." /> : (
          <div className="space-y-2">
            {projects.map((p) => (
              <div key={p.project_id} className="flex items-center justify-between border border-[#E4DED3] rounded-xl p-3.5 bg-[#FAF8F4]">
                <div>
                  <div className="font-mono text-xs font-semibold">{p.project_code} · {p.project_name}</div>
                  <div className="text-xs text-[#6A717D] mt-0.5">Baseline: {p.baseline_approved ? "Approved" : "Pending"}</div>
                </div>
                <div className="flex items-center gap-2">
                  <StatusBadge status={p.status} />
                  {p.status === "CLOSED_READ_ONLY" && canWaiveOrReopen && (
                    <button onClick={() => reopenProject(p.project_id)} className="btn-primary text-xs py-1 px-2.5">
                      Controlled Reopen
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </SectionCard>
    </div>
  );
}
