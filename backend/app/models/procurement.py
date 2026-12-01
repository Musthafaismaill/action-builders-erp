from datetime import datetime, date
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Supplier(Base):
    __tablename__ = "supplier"

    supplier_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    supplier_code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    legal_name: Mapped[str] = mapped_column(String(200), nullable=False)
    trn_status: Mapped[str] = mapped_column(String(40), nullable=False, default="VERIFIED")
    payment_terms: Mapped[str | None] = mapped_column(String(120), nullable=True)
    approval_status: Mapped[str] = mapped_column(String(40), nullable=False, default="APPROVED")
    is_subcontractor: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class PurchaseRequisition(Base):
    __tablename__ = "purchase_requisition"

    pr_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    requirement_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("material_requirement.requirement_id"), nullable=True)
    requested_by: Mapped[int] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=False)
    pr_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    required_date: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> PENDING_APPROVAL -> APPROVED -> ORDERED | REJECTED

    items: Mapped[list["PurchaseRequisitionItem"]] = relationship(back_populates="pr", cascade="all, delete-orphan")


class PurchaseRequisitionItem(Base):
    __tablename__ = "purchase_requisition_item"

    pr_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pr_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("purchase_requisition.pr_id"), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    uom: Mapped[str] = mapped_column(String(30), nullable=False)

    pr: Mapped["PurchaseRequisition"] = relationship(back_populates="items")


class SupplierQuote(Base):
    __tablename__ = "supplier_quote"

    quote_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    pr_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("purchase_requisition.pr_id"), nullable=False)
    supplier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("supplier.supplier_id"), nullable=False)
    unit_rate_ex_vat: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    freight_landed_cost: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    vat_excl_landed_total: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    lead_time_days: Mapped[int] = mapped_column(BigInteger, nullable=False, default=3)
    is_selected: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)


class PurchaseOrder(Base):
    __tablename__ = "purchase_order"

    po_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    supplier_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("supplier.supplier_id"), nullable=False)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    pr_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("purchase_requisition.pr_id"), nullable=True)
    po_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    subtotal_ex_vat: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    vat_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    total_amount: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> PENDING_APPROVAL -> ISSUED -> PARTIALLY_RECEIVED -> RECEIVED -> CLOSED
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)

    items: Mapped[list["PurchaseOrderItem"]] = relationship(back_populates="po", cascade="all, delete-orphan")


class PurchaseOrderItem(Base):
    __tablename__ = "purchase_order_item"

    po_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    po_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("purchase_order.po_id"), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    uom: Mapped[str] = mapped_column(String(30), nullable=False)
    unit_rate_ex_vat: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    line_total_ex_vat: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)

    po: Mapped["PurchaseOrder"] = relationship(back_populates="items")


class Grn(Base):
    __tablename__ = "grn"

    grn_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    po_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("purchase_order.po_id"), nullable=False)
    warehouse_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("warehouse.warehouse_id"), nullable=False)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    grn_no: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    delivery_note_no: Mapped[str] = mapped_column(String(80), nullable=False)
    photo_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="POSTED")
    # POSTED, PARTIAL_QUARANTINE, REJECTED_QUARANTINED

    items: Mapped[list["GrnItem"]] = relationship(back_populates="grn", cascade="all, delete-orphan")


class GrnItem(Base):
    __tablename__ = "grn_item"

    grn_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    grn_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("grn.grn_id"), nullable=False)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    delivered_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    accepted_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    rejected_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    batch_serial_ref: Mapped[str | None] = mapped_column(String(80), nullable=True)
    quarantine_claim_ref: Mapped[str | None] = mapped_column(String(120), nullable=True)

    grn: Mapped["Grn"] = relationship(back_populates="items")


class StockLedger(Base):
    __tablename__ = "stock_ledger"

    stock_txn_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    location_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("storage_location.location_id"), nullable=False)
    project_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=True)
    work_order_id: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    qty_delta: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    unit_cost: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    txn_type: Mapped[str] = mapped_column(String(40), nullable=False)
    # GRN_RECEIPT, QUARANTINE_IN, RESERVE, TRANSFER_DISPATCH, TRANSFER_IN_TRANSIT, TRANSFER_ACCEPT, ISSUE_WO, RETURN, VARIANCE_WRITEOFF
    source_doc_ref: Mapped[str] = mapped_column(String(80), nullable=False)
    posted_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
