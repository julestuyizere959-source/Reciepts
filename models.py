from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, Text
from sqlalchemy.orm import relationship
from datetime import datetime
from database import Base


class Receipt(Base):
    __tablename__ = "receipts"

    id             = Column(Integer, primary_key=True, index=True)
    company_name   = Column(String, nullable=False)
    company_address= Column(String)
    company_city   = Column(String)
    company_phone  = Column(String)
    company_tin    = Column(String)          # Rwanda TIN (9 digits)

    server         = Column(String)
    station        = Column(String)
    order_number   = Column(String, nullable=False)
    service_type   = Column(String, default="Dine In")
    table_number   = Column(String)
    room_number    = Column(String)

    customer_name  = Column(String)
    customer_phone = Column(String)

    subtotal       = Column(Float, nullable=False)
    tax            = Column(Float, default=0.0)
    discount       = Column(Float, default=0.0)
    total          = Column(Float, nullable=False)
    currency       = Column(String, default="Rwf")
    payment_method = Column(String)
    notes          = Column(Text)

    ebm_invoice_number = Column(String)      # EBM / KRA invoice number
    transaction_token  = Column(String, unique=True, index=True, nullable=True)
    pdf_path           = Column(String)
    created_at         = Column(DateTime, default=datetime.utcnow)

    items = relationship("ReceiptItem", back_populates="receipt", cascade="all, delete-orphan")


class ReceiptItem(Base):
    __tablename__ = "receipt_items"

    id          = Column(Integer, primary_key=True, index=True)
    receipt_id  = Column(Integer, ForeignKey("receipts.id"), nullable=False)
    name        = Column(String, nullable=False)
    category    = Column(String, default="food")
    quantity    = Column(Float, nullable=False)
    unit_price  = Column(Float, nullable=False)
    total_price = Column(Float, nullable=False)

    receipt = relationship("Receipt", back_populates="items")
