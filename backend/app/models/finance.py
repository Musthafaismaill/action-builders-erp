from datetime import datetime, date
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base


class MaterialReconciliation(Base):
    __tablename__ = "material_reconciliation"

    reconciliation_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    work_order_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("work_order.work_order_id"), nullable=True)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    issued_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    consumed_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    returned_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    waste_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    damage_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    variance_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    variance_value: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    unexplained_variance: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    investigation_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> PENDING_INVESTIGATION -> POSTED
    posted_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class Subcontract(Base):
    __tablename__ = "subcontract"

    subcontract_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    supplier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("supplier.supplier_id"), nullable=False)
    contract_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    scope_description: Mapped[str] = mapped_column(Text, nullable=False)
    contract_value: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    retention_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False, default=10.0)
    advance_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class SubcontractCertificate(Base):
    __tablename__ = "subcontract_certificate"

    certificate_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    subcontract_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("subcontract.subcontract_id"), nullable=False)
    certificate_no: Mapped[str] = mapped_column(String(40), nullable=False)
    gross_value: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    retention: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    deductions: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    net_value: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="DRAFT")
    # DRAFT -> CERTIFIED -> BILLED


class ClientIpc(Base):
    __tablename__ = "client_ipc"

    ipc_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    ipc_no: Mapped[str] = mapped_column(String(40), nullable=False)
    valuation_date: Mapped[date] = mapped_column(Date, nullable=False)
    gross_claim: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    retention: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    advance_recovery: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    certified_value: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    vat_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    net_receivable: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    collected_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    query_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> SUBMITTED -> QUERY_REJECTED -> CERTIFIED -> INVOICED -> PAID


class SupplierInvoice(Base):
    __tablename__ = "supplier_invoice"

    invoice_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("supplier.supplier_id"), nullable=False)
    po_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("purchase_order.po_id"), nullable=True)
    grn_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("grn.grn_id"), nullable=True)
    certificate_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("subcontract_certificate.certificate_id"), nullable=True)
    invoice_no: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False)
    subtotal_ex_vat: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    vat_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    three_way_match_status: Mapped[str] = mapped_column(String(40), nullable=False, default="MATCHED")
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="APPROVED")


class PaymentVoucher(Base):
    __tablename__ = "payment_voucher"

    payment_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("supplier.supplier_id"), nullable=True)
    invoice_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("supplier_invoice.invoice_id"), nullable=True)
    ipc_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("client_ipc.ipc_id"), nullable=True)
    pay_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    direction: Mapped[str] = mapped_column(String(20), nullable=False, default="OUTGOING")
    # OUTGOING (Supplier/Subcontractor), INCOMING (Client IPC Receipt)
    payment_method: Mapped[str] = mapped_column(String(40), nullable=False, default="BANK_TRANSFER")
    # BANK_TRANSFER, PDC_CHEQUE, CASH
    pdc_clearance_status: Mapped[str] = mapped_column(String(40), nullable=False, default="CLEARED")
    amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="SETTLED")
    paid_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
