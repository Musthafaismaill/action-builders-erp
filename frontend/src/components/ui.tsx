"use client";

import React, { useEffect, useId, useRef } from "react";
import { ShieldAlert, X } from "lucide-react";

export function BrandMark({ className = "w-8 h-8" }: { className?: string }) {
  return (
    <svg viewBox="0 0 36 36" fill="none" className={className} aria-hidden="true">
      <rect width="36" height="36" rx="9" fill="#C26D2D" />
      <path d="M9 27L18 9L27 27H22.2L18 18.2L13.8 27H9Z" fill="#FAF8F4" />
      <path d="M14.5 23H21.5" stroke="#15191E" strokeWidth="2.4" strokeLinecap="round" />
    </svg>
  );
}

const TONE_MAP: Record<string, string> = {
  APPROVED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  CERTIFIED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  ACCEPTED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  POSTED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  PAID: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  SETTLED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  CLEARED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  MATCHED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  COMPLETED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  ACTIVE: "bg-[#EBF2FE] text-[#1D4ED8] border-[#C9DCFC]",
  VERIFIED: "bg-[#E8F5EE] text-[#146C43] border-[#CBEAD8]",
  ISSUED: "bg-[#EBF2FE] text-[#1D4ED8] border-[#C9DCFC]",
  IN_PROGRESS: "bg-[#EBF2FE] text-[#1D4ED8] border-[#C9DCFC]",
  RESERVED: "bg-[#EBF2FE] text-[#1D4ED8] border-[#C9DCFC]",
  RECEIVED: "bg-[#EBF2FE] text-[#1D4ED8] border-[#C9DCFC]",
  PENDING_APPROVAL: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  PENDING_FINANCE: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  RATE_PENDING: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  PENDING_INVESTIGATION: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  SUBMITTED: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  PENDING: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  PR_RAISED: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  PARTIAL_QUARANTINE: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  ISSUED_PENDING: "bg-[#FDF3E3] text-[#9A5B13] border-[#F5DCB2]",
  REVISION_REQUIRED: "bg-[#FEECEB] text-[#B42318] border-[#FACAC7]",
  REJECTED: "bg-[#FEECEB] text-[#B42318] border-[#FACAC7]",
  NCR_REWORK: "bg-[#FEECEB] text-[#B42318] border-[#FACAC7]",
  QUERY_REJECTED: "bg-[#FEECEB] text-[#B42318] border-[#FACAC7]",
  CLOSED_READ_ONLY: "bg-[#ECE8E1] text-[#3E434C] border-[#D3CCC0]",
  INACTIVE: "bg-[#FEECEB] text-[#B42318] border-[#FACAC7]",
  UNRESERVED: "bg-[#F2EFE9] text-[#5D6470] border-[#DFD8CC]",
};

export function StatusBadge({ status }: { status: string }) {
  const cls = TONE_MAP[status] || "bg-[#F2EFE9] text-[#49505C] border-[#DFD8CC]";
  return (
    <span className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-[11px] font-semibold tracking-wide border ${cls}`}>
      {status.replaceAll("_", " ")}
    </span>
  );
}

export function StatTile({ label, value, sub, accent = "default" }: { label: string; value: string | number; sub?: string; accent?: "default" | "copper" | "forest" | "crimson" }) {
  const accentBorder =
    accent === "copper"
      ? "border-l-4 border-l-[#C26D2D]"
      : accent === "forest"
      ? "border-l-4 border-l-[#175C47]"
      : accent === "crimson"
      ? "border-l-4 border-l-[#B42318]"
      : "border-l-4 border-l-[#15191E]";
  return (
    <div className={`card-surface p-4 ${accentBorder}`}>
      <div className="text-[11px] font-semibold uppercase tracking-wider text-[#6A717D]">{label}</div>
      <div className="text-xl font-bold text-[#171A1F] mt-1 tabular-nums">{value}</div>
      {sub && <div className="text-xs text-[#6A717D] mt-0.5">{sub}</div>}
    </div>
  );
}

export function SectionCard({
  title,
  subtitle,
  actions,
  children,
}: {
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="card-surface overflow-hidden">
      <div className="px-5 py-4 border-b border-[#E4DED3] flex flex-wrap items-center justify-between gap-3 bg-[#FAF8F4]">
        <div>
          <h3 className="text-sm font-bold text-[#171A1F] tracking-tight">{title}</h3>
          {subtitle && <p className="text-xs text-[#6A717D] mt-0.5">{subtitle}</p>}
        </div>
        {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
      </div>
      <div className="p-5">{children}</div>
    </section>
  );
}

const FOCUSABLE_SELECTOR =
  'a[href], button:not([disabled]), input:not([disabled]):not([type="hidden"]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';

function getFocusableElements(container: HTMLElement | null): HTMLElement[] {
  if (!container) return [];
  return Array.from(container.querySelectorAll<HTMLElement>(FOCUSABLE_SELECTOR)).filter(
    (el) => el.getClientRects().length > 0 && window.getComputedStyle(el).visibility !== "hidden"
  );
}

function useModalFocusTrap(
  open: boolean,
  panelRef: React.RefObject<HTMLDivElement | null>,
  onClose: () => void,
  skipInitialSelector?: string
) {
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const onCloseRef = useRef(onClose);
  onCloseRef.current = onClose;

  useEffect(() => {
    if (!open) return;

    const prevFocused = document.activeElement instanceof HTMLElement ? document.activeElement : null;
    previousFocusRef.current = prevFocused;

    const rafId = window.requestAnimationFrame(() => {
      const panel = panelRef.current;
      if (!panel) return;
      const focusables = getFocusableElements(panel);
      const firstControl =
        (skipInitialSelector ? focusables.find((el) => !el.matches(skipInitialSelector)) : undefined) || focusables[0];
      if (firstControl) {
        firstControl.focus();
      } else {
        panel.focus();
      }
    });

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.isComposing || e.keyCode === 229) return;
      if (e.key === "Escape") {
        e.preventDefault();
        e.stopPropagation();
        onCloseRef.current();
        return;
      }
      if (e.key !== "Tab") return;

      const panel = panelRef.current;
      if (!panel) return;
      const focusables = getFocusableElements(panel);
      if (focusables.length === 0) {
        e.preventDefault();
        panel.focus();
        return;
      }
      const first = focusables[0];
      const last = focusables[focusables.length - 1];
      const active = document.activeElement as HTMLElement | null;

      if (e.shiftKey) {
        if (!active || !panel.contains(active) || active === first) {
          e.preventDefault();
          last.focus();
        }
      } else if (!active || !panel.contains(active) || active === last) {
        e.preventDefault();
        first.focus();
      }
    };

    const handleFocusIn = (e: FocusEvent) => {
      const panel = panelRef.current;
      const target = e.target as Node | null;
      if (!panel || (target && panel.contains(target))) return;
      const focusables = getFocusableElements(panel);
      if (focusables[0]) {
        focusables[0].focus();
      } else {
        panel.focus();
      }
    };

    document.addEventListener("keydown", handleKeyDown, true);
    document.addEventListener("focusin", handleFocusIn, true);

    return () => {
      window.cancelAnimationFrame(rafId);
      document.removeEventListener("keydown", handleKeyDown, true);
      document.removeEventListener("focusin", handleFocusIn, true);
      const opener = previousFocusRef.current;
      previousFocusRef.current = null;
      if (opener && opener.isConnected) {
        opener.focus();
      }
    };
  }, [open, panelRef, skipInitialSelector]);
}

export function Drawer({
  open,
  onClose,
  title,
  subtitle,
  children,
}: {
  open: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  children: React.ReactNode;
}) {
  const titleId = useId();
  const subtitleId = useId();
  const panelRef = useRef<HTMLDivElement | null>(null);
  useModalFocusTrap(open, panelRef, onClose, '[aria-label="Close dialog"]');

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-[#15191E]/45 backdrop-blur-[2px]">
      <div
        ref={panelRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={subtitle ? subtitleId : undefined}
        tabIndex={-1}
        className="w-full max-w-xl bg-white h-full shadow-2xl border-l border-[#E4DED3] flex flex-col outline-none"
      >
        <div className="px-6 py-4 border-b border-[#E4DED3] flex items-center justify-between bg-[#FAF8F4]">
          <div>
            <h3 id={titleId} className="text-base font-bold text-[#171A1F]">{title}</h3>
            {subtitle && <p id={subtitleId} className="text-xs text-[#6A717D] mt-0.5">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close dialog"
            className="p-1.5 rounded-lg hover:bg-[#EDE8DF] text-[#5D6470]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="flex-1 overflow-y-auto p-6">{children}</div>
      </div>
    </div>
  );
}

export function RbacDeniedModal({
  open,
  onClose,
  message,
  authorizedRoles,
  reason,
}: {
  open: boolean;
  onClose: () => void;
  message: string;
  authorizedRoles?: string;
  reason?: string;
}) {
  const titleId = useId();
  const descId = useId();
  const panelRef = useRef<HTMLDivElement | null>(null);
  useModalFocusTrap(open, panelRef, onClose);

  if (!open) return null;
  return (
    <div className="fixed inset-0 z-[60] flex items-center justify-center p-4 bg-[#15191E]/55 backdrop-blur-[2px]">
      <div
        ref={panelRef}
        role="alertdialog"
        aria-modal="true"
        aria-labelledby={titleId}
        aria-describedby={descId}
        tabIndex={-1}
        className="w-full max-w-md bg-white rounded-2xl shadow-2xl border border-[#E4DED3] overflow-hidden outline-none"
      >
        <div className="px-6 py-4 bg-[#FEECEB] border-b border-[#FACAC7] flex items-center justify-between">
          <div className="flex items-center gap-2.5 text-[#B42318]">
            <ShieldAlert className="w-5 h-5 shrink-0" />
            <h3 id={titleId} className="text-sm font-bold tracking-tight">Role-Based Access Restricted</h3>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close access restriction notice"
            className="p-1 rounded-lg hover:bg-[#FACAC7]/40 text-[#B42318]"
          >
            <X className="w-4 h-4" />
          </button>
        </div>
        <div className="p-6 space-y-4">
          <p id={descId} className="text-sm font-semibold text-[#171A1F] leading-relaxed">
            {message}
          </p>
          {authorizedRoles && (
            <div className="p-3 rounded-xl bg-[#FAF8F4] border border-[#E4DED3] text-xs text-[#5D6470]">
              <span className="font-semibold text-[#171A1F]">Authorized Account(s): </span>
              <span className="font-mono text-[#C26D2D] font-semibold">{authorizedRoles}</span>
            </div>
          )}
          {reason && (
            <p className="text-xs text-[#6A717D] leading-relaxed">{reason}</p>
          )}
          <div className="pt-1 flex justify-end">
            <button type="button" onClick={onClose} className="btn-primary px-5">
              Understood
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}

export function EmptyState({ text }: { text: string }) {
  return <div className="py-10 text-center text-sm text-[#7A818D] bg-[#FAF8F4] rounded-xl border border-dashed border-[#D8D0C3]">{text}</div>;
}
