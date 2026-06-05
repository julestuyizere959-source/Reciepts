from pydantic import BaseModel, Field, field_validator
from typing import List, Optional
from datetime import datetime


# ── Character limits (driven by 80mm / 42-char thermal line) ─────────────────
#
#   80mm roll @ 8.5pt Courier ≈ 42 chars/line
#   Company name scales font down, so we allow up to 40 chars.
#   Two-column rows (label + price) leave ~27 chars for the item label;
#   anything longer wraps to the next line automatically.
#   Limits below are enforced at the API boundary before any PDF is generated.

class ItemCreate(BaseModel):
    name:        str   = Field(..., min_length=1, max_length=60,
                               description="Item / service description (wraps if >27 chars)")
    category:    str   = Field("food", max_length=20,
                               description="food | drinks | room | delivery | other")
    quantity:    float = Field(..., gt=0, le=9999)
    unit_price:  float = Field(..., ge=0)
    total_price: float = Field(..., ge=0)

    @field_validator('name')
    @classmethod
    def name_not_blank(cls, v: str) -> str:
        if not v.strip():
            raise ValueError('Item name must not be blank.')
        return v.strip()

    @field_validator('total_price')
    @classmethod
    def total_matches_qty_price(cls, v: float, info) -> float:
        data = info.data
        qty = data.get('quantity', 0)
        up  = data.get('unit_price', 0)
        expected = round(qty * up, 2)
        if abs(v - expected) > 0.02:
            raise ValueError(
                f"total_price {v} does not match quantity × unit_price "
                f"({qty} × {up} = {expected})."
            )
        return v


class ItemResponse(ItemCreate):
    id: int

    class Config:
        from_attributes = True


class ReceiptCreate(BaseModel):
    # ── Company override ── leave blank to use config defaults ──────────
    company_name:    Optional[str] = Field(None, max_length=40,
        description="Max 40 chars — font auto-scales for long names")
    company_address: Optional[str] = Field(None, max_length=42)
    company_city:    Optional[str] = Field(None, max_length=42)
    company_phone:   Optional[str] = Field(None, max_length=20)
    company_tin:     Optional[str] = Field(None, max_length=15,
        description="Rwanda TIN — 9 digits, e.g. 123456789")

    # ── Transaction ──────────────────────────────────────────────────────
    server:       Optional[str] = Field(None, max_length=25,
        description="Driver / agent name")
    station:      Optional[str] = Field(None, max_length=10,
        description="Vehicle plate or fleet number")
    order_number: str            = Field(..., min_length=1, max_length=20,
        description="Booking / trip reference number")
    service_type: str            = Field("Airport Transfer", max_length=20)
    table_number: Optional[str] = Field(None, max_length=40,
        description="Pick-up point / location")
    room_number:  Optional[str] = Field(None, max_length=40,
        description="Drop-off point / destination")

    # ── Customer ─────────────────────────────────────────────────────────
    customer_name:  Optional[str] = Field(None, max_length=35)
    customer_phone: Optional[str] = Field(None, max_length=15)

    # ── Line items ───────────────────────────────────────────────────────
    items: List[ItemCreate] = Field(..., min_length=1, max_length=100,
        description="At least 1 item; maximum 100 items per receipt")

    # ── EBM / KRA ────────────────────────────────────────────────────────
    ebm_invoice_number: Optional[str] = Field(None, max_length=30,
        description="KRA / EBM invoice number (required for VAT-registered businesses)")

    # ── Financials ───────────────────────────────────────────────────────
    subtotal:       float           = Field(..., ge=0)
    tax:            float           = Field(0.0, ge=0)
    discount:       float           = Field(0.0, ge=0)
    total:          float           = Field(..., ge=0)
    currency:       Optional[str]  = Field(None, max_length=5)
    payment_method: Optional[str]  = Field(None, max_length=30)
    notes:          Optional[str]  = Field(None, max_length=300)

    @field_validator('items')
    @classmethod
    def at_least_one_item(cls, v):
        if not v:
            raise ValueError('At least one item is required.')
        return v

    @field_validator('total')
    @classmethod
    def total_is_consistent(cls, v: float, info) -> float:
        data     = info.data
        subtotal = data.get('subtotal', 0)
        tax      = data.get('tax',      0)
        discount = data.get('discount', 0)
        # Use max(0, ...) to match client-side Math.max(0, subtotal+tax-discount)
        expected = round(max(0.0, subtotal + tax - discount), 2)
        if abs(v - expected) > 0.05:
            raise ValueError(
                f"total {v} does not match subtotal + tax − discount "
                f"({subtotal} + {tax} − {discount} = {expected})."
            )
        return v


class ReceiptResponse(BaseModel):
    id:                int
    order_number:      str
    total:             float
    currency:          str
    transaction_token: Optional[str]
    digital_url:       str
    pdf_url:           str
    created_at:        datetime

    class Config:
        from_attributes = True


class ReceiptDetail(BaseModel):
    id:              int
    company_name:    str
    company_address: Optional[str]
    company_city:    Optional[str]
    company_phone:   Optional[str]
    company_tin:     Optional[str]
    server:          Optional[str]
    station:         Optional[str]
    order_number:    str
    service_type:    str
    table_number:    Optional[str]
    room_number:     Optional[str]
    customer_name:   Optional[str]
    customer_phone:  Optional[str]
    items:           List[ItemResponse]
    subtotal:        float
    tax:             float
    discount:        float
    total:           float
    currency:        str
    payment_method:     Optional[str]
    notes:              Optional[str]
    ebm_invoice_number: Optional[str]
    transaction_token:  Optional[str]
    created_at:         datetime
    digital_url:        Optional[str] = None
    pdf_url:            Optional[str] = None

    class Config:
        from_attributes = True
