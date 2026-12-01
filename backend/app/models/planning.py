from datetime import datetime, date
from sqlalchemy import BigInteger, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


class Activity(Base):
    __tablename__ = "activity"

    activity_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    parent_activity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("activity.activity_id"), nullable=True)
    activity_code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    depends_on_activity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("activity.activity_id"), nullable=True)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="PLANNED")


class BoqRevision(Base):
    __tablename__ = "boq_revision"

    boq_revision_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    revision_no: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    title: Mapped[str] = mapped_column(String(200), nullable=False, default="Baseline Rev 1")
    materials_estimate: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    labour_estimate: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    equipment_estimate: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    subcontract_estimate: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    total_cost_estimate: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    total_sell_value: Mapped[float] = mapped_column(Numeric(18, 2), default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(40), nullable=False, default="DRAFT")
    # DRAFT -> PENDING_APPROVAL -> APPROVED | REVISION_REQUIRED
    created_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    approved_by_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("users.user_id"), nullable=True)

    items: Mapped[list["BoqItem"]] = relationship(back_populates="boq_revision", cascade="all, delete-orphan")


class BoqItem(Base):
    __tablename__ = "boq_item"

    boq_item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    boq_revision_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("boq_revision.boq_revision_id"), nullable=False)
    activity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("activity.activity_id"), nullable=True)
    material_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=True)
    item_no: Mapped[str] = mapped_column(String(40), nullable=False)
    cost_type: Mapped[str] = mapped_column(String(30), nullable=False, default="MATERIAL")
    # MATERIAL, LABOUR, EQUIPMENT, SUBCONTRACT
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    uom: Mapped[str] = mapped_column(String(30), nullable=False)
    rate: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False)
    sell_rate: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    wastage_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False, default=0)
    cost_code: Mapped[str] = mapped_column(String(40), nullable=False, default="CC-MAT")

    boq_revision: Mapped["BoqRevision"] = relationship(back_populates="items")


class Material(Base):
    __tablename__ = "material"

    material_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    item_code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    base_uom: Mapped[str] = mapped_column(String(30), nullable=False)
    tracking_type: Mapped[str] = mapped_column(String(40), nullable=False, default="STANDARD")
    # STANDARD, BATCH, SERIAL
    tolerance_policy_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False, default=2.0)
    wastage_norm_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False, default=3.0)
    standard_rate: Mapped[float] = mapped_column(Numeric(18, 2), nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(30), nullable=False, default="ACTIVE")


class MaterialRequirement(Base):
    __tablename__ = "material_requirement"

    requirement_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    project_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("project.project_id"), nullable=False)
    activity_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("activity.activity_id"), nullable=True)
    boq_item_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("boq_item.boq_item_id"), nullable=True)
    material_id: Mapped[int] = mapped_column(BigInteger, ForeignKey("material.material_id"), nullable=False)
    net_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    wastage_pct: Mapped[float] = mapped_column(Numeric(6, 2), nullable=False, default=0)
    required_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False)
    required_date: Mapped[date] = mapped_column(Date, nullable=False)
    on_hand_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    reserved_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    project_stock_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    inbound_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    shortage_qty: Mapped[float] = mapped_column(Numeric(18, 3), nullable=False, default=0)
    surplus_warehouse_id: Mapped[int | None] = mapped_column(BigInteger, ForeignKey("warehouse.warehouse_id"), nullable=True)
    reservation_status: Mapped[str] = mapped_column(String(40), nullable=False, default="UNRESERVED")
    # UNRESERVED, RESERVED, TRANSFER_DISPATCHED, TRANSFER_ACCEPTED, PR_RAISED, ORDERED, FULFILLED
