import base64
import io
import os
import random
import uuid
from datetime import datetime
from typing import List

from fastapi import FastAPI, HTTPException, Request, Depends
from fastapi.responses import HTMLResponse, StreamingResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session

import config
import models
import schemas
from database import engine, get_db
from receipt_engine import generate_receipt_pdf

models.Base.metadata.create_all(bind=engine)

app = FastAPI(title="Dare Rides Receipt System", version="2.0.0")

os.makedirs("static", exist_ok=True)
app.mount("/static", StaticFiles(directory="static"), name="static")

templates = Jinja2Templates(directory="templates")


# ── Token generation ──────────────────────────────────────────────────────────

def _generate_token(company_name: str) -> str:
    """Unique transaction token: {CO}-{YYMMDD}-{6 hex} e.g. DARE-260603-A1B2C3"""
    prefix = ''.join(c for c in (company_name or 'TXN').upper() if c.isalpha())[:4] or 'TXN'
    date_part = datetime.utcnow().strftime("%y%m%d")
    unique_part = uuid.uuid4().hex[:6].upper()
    return f"{prefix}-{date_part}-{unique_part}"


# ── Helper: build the dict receipt_engine expects from a DB row ───────────────

def _pdf_data(receipt: models.Receipt) -> dict:
    return {
        "company_name":       receipt.company_name,
        "address_lines":      [receipt.company_address, receipt.company_city, receipt.company_phone],
        "tin":                receipt.company_tin,
        "ebm_invoice_number": receipt.ebm_invoice_number,
        "transaction_token":  receipt.transaction_token,
        "server":             receipt.server,
        "station":            receipt.station,
        "order_number":       receipt.order_number,
        "service_type":       receipt.service_type,
        "table":              receipt.table_number,
        "room":               receipt.room_number,
        "customer_name":      receipt.customer_name,
        "customer_phone":     receipt.customer_phone,
        "items": [
            {"quantity": i.quantity, "name": i.name, "category": i.category, "total_price": i.total_price}
            for i in receipt.items
        ],
        "subtotal":       receipt.subtotal,
        "tax":            receipt.tax,
        "discount":       receipt.discount,
        "total":          receipt.total,
        "currency":       receipt.currency,
        "payment_method": receipt.payment_method,
        "ticket_number":  receipt.id,
        "timestamp":      receipt.created_at.strftime("%m/%d/%Y %I:%M:%S %p"),
    }


def _base_url(request: Request) -> str:
    configured = config.COMPANY.get("base_url", "").strip()
    if configured and configured != "http://localhost:8000":
        return configured.rstrip("/")
    base = str(request.base_url).rstrip("/")
    if request.headers.get("x-forwarded-proto") == "https":
        base = base.replace("http://", "https://", 1)
    return base


def _pdf_url(request: Request, receipt_id: int) -> str:
    return f"{_base_url(request)}/api/receipts/{receipt_id}/pdf"


def _receipt_url(request: Request, receipt_id: int) -> str:
    return f"{_base_url(request)}/receipts/{receipt_id}"


# ── Barcode helper (for the web receipt page) ─────────────────────────────────

def _barcode_b64(token: str) -> str:
    from barcode import Code128
    from barcode.writer import ImageWriter
    buf = io.BytesIO()
    Code128(token, writer=ImageWriter()).write(buf, options={
        "module_height": 10.0,
        "write_text": False,
        "quiet_zone": 3.0,
        "background": "white",
        "foreground": "black",
    })
    buf.seek(0)
    return base64.b64encode(buf.getvalue()).decode()


# ── Dashboard ─────────────────────────────────────────────────────────────────

@app.get("/", response_class=HTMLResponse)
async def dashboard(request: Request):
    return templates.TemplateResponse(request, "dashboard.html", {"company": config.COMPANY})


# ── Health check ──────────────────────────────────────────────────────────────

@app.get("/health")
def health():
    return {"status": "ok"}


# ── Create receipt ────────────────────────────────────────────────────────────

@app.post("/api/receipts", response_model=schemas.ReceiptResponse)
def create_receipt(payload: schemas.ReceiptCreate, request: Request, db: Session = Depends(get_db)):
    co = config.COMPANY
    company_name = payload.company_name or co["name"]

    receipt = models.Receipt(
        company_name       = company_name,
        company_address    = payload.company_address or co["address"],
        company_city       = payload.company_city    or co["city"],
        company_phone      = payload.company_phone   or co["phone"],
        company_tin        = payload.company_tin     or co.get("tin") or None,
        server             = payload.server,
        station            = payload.station,
        order_number       = payload.order_number,
        service_type       = payload.service_type,
        table_number       = payload.table_number,
        room_number        = payload.room_number,
        customer_name      = payload.customer_name,
        customer_phone     = payload.customer_phone,
        subtotal           = payload.subtotal,
        tax                = payload.tax,
        discount           = payload.discount,
        total              = payload.total,
        currency           = payload.currency or co["currency"],
        payment_method     = payload.payment_method,
        notes              = payload.notes,
        ebm_invoice_number = payload.ebm_invoice_number or None,
        transaction_token  = _generate_token(company_name),
        created_at         = datetime.utcnow(),
    )
    db.add(receipt)
    db.flush()

    for it in payload.items:
        db.add(models.ReceiptItem(
            receipt_id  = receipt.id,
            name        = it.name,
            category    = it.category,
            quantity    = it.quantity,
            unit_price  = it.unit_price,
            total_price = it.total_price,
        ))

    db.commit()
    db.refresh(receipt)

    return schemas.ReceiptResponse(
        id                = receipt.id,
        order_number      = receipt.order_number,
        total             = receipt.total,
        currency          = receipt.currency,
        transaction_token = receipt.transaction_token,
        digital_url       = _receipt_url(request, receipt.id),
        pdf_url           = _pdf_url(request, receipt.id),
        created_at        = receipt.created_at,
    )


# ── Digital receipt page ──────────────────────────────────────────────────────

@app.get("/receipts/{receipt_id}", response_class=HTMLResponse)
def view_receipt(receipt_id: int, request: Request, db: Session = Depends(get_db)):
    receipt = db.query(models.Receipt).filter(models.Receipt.id == receipt_id).first()
    if not receipt:
        raise HTTPException(status_code=404, detail="Receipt not found")
    pdf_url = _pdf_url(request, receipt_id)
    token = receipt.transaction_token or f"TXN-{receipt_id:06d}"
    barcode_b64 = _barcode_b64(token)
    return templates.TemplateResponse(request, "receipt.html", {
        "r": receipt,
        "pdf_url": pdf_url,
        "barcode_b64": barcode_b64,
        "token": token,
    })


# ── Token shortcut: scan barcode → redirect to PDF ───────────────────────────

@app.get("/r/{token}")
def receipt_by_token(token: str, db: Session = Depends(get_db), request: Request = None):
    receipt = db.query(models.Receipt).filter(models.Receipt.transaction_token == token).first()
    if not receipt:
        raise HTTPException(status_code=404, detail="No receipt found for this token")
    return RedirectResponse(url=_pdf_url(request, receipt.id))


# ── Download PDF ──────────────────────────────────────────────────────────────

@app.get("/api/receipts/{receipt_id}/pdf")
def download_pdf(receipt_id: int, request: Request, db: Session = Depends(get_db)):
    receipt = db.query(models.Receipt).filter(models.Receipt.id == receipt_id).first()
    if not receipt:
        raise HTTPException(status_code=404, detail="Receipt not found")
    pdf_bytes = generate_receipt_pdf(_pdf_data(receipt))
    return StreamingResponse(
        io.BytesIO(pdf_bytes),
        media_type="application/pdf",
        headers={"Content-Disposition": f"inline; filename=receipt_{receipt_id}.pdf"},
    )


# ── JSON detail ───────────────────────────────────────────────────────────────

@app.get("/api/receipts/{receipt_id}", response_model=schemas.ReceiptDetail)
def get_receipt(receipt_id: int, request: Request, db: Session = Depends(get_db)):
    receipt = db.query(models.Receipt).filter(models.Receipt.id == receipt_id).first()
    if not receipt:
        raise HTTPException(status_code=404, detail="Receipt not found")
    detail             = schemas.ReceiptDetail.model_validate(receipt)
    detail.digital_url = _receipt_url(request, receipt_id)
    detail.pdf_url     = _pdf_url(request, receipt_id)
    return detail


# ── Recent receipts list ──────────────────────────────────────────────────────

@app.get("/api/receipts", response_model=List[schemas.ReceiptResponse])
def list_receipts(request: Request, skip: int = 0, limit: int = 50, db: Session = Depends(get_db)):
    rows = (
        db.query(models.Receipt)
        .order_by(models.Receipt.created_at.desc())
        .offset(skip).limit(limit).all()
    )
    return [
        schemas.ReceiptResponse(
            id                = r.id,
            order_number      = r.order_number,
            total             = r.total,
            currency          = r.currency,
            transaction_token = r.transaction_token,
            digital_url       = _receipt_url(request, r.id),
            pdf_url           = _pdf_url(request, r.id),
            created_at        = r.created_at,
        )
        for r in rows
    ]
