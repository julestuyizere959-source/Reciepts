"""
Thermal-style receipt PDF generator — 80 mm wide (standard thermal roll).
Height is calculated dynamically from actual content, including wrapped lines.
"""
import io
from barcode import Code128
from barcode.writer import ImageWriter
from reportlab.pdfgen import canvas
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader


RECEIPT_WIDTH = 80 * mm
MARGIN        = 3.5 * mm
FS            = 8.5    # normal body font (pts)
FSS           = 7.0    # small (address, notes)
FSL           = 14.0   # large (company name, TOTAL)
FSM           = 10.0   # medium (ticket #, THANK YOU)
LINE_GAP      = 1.4 * mm   # vertical gap added after each line

CHAR_RATIO    = 0.6


# ── Typography helpers ────────────────────────────────────────────────────────

def _char_w(size: float) -> float:
    return size * CHAR_RATIO


def _max_chars(size: float, available_pt: float) -> int:
    return max(1, int(available_pt / _char_w(size)))


def _line_h(size: float) -> float:
    return size * 0.38 * mm + LINE_GAP


def _fit_font(text: str, available_pt: float, max_size=14.0, min_size=8.0) -> float:
    for size in range(int(max_size), int(min_size) - 1, -1):
        if len(text) * _char_w(size) <= available_pt:
            return float(size)
    return min_size


# ── Line wrapping ─────────────────────────────────────────────────────────────

def _wrap(text: str, max_chars: int) -> list:
    if not text:
        return ['']
    if len(text) <= max_chars:
        return [text]
    lines, current = [], ''
    for word in text.split():
        while len(word) > max_chars:
            lines.append(word[:max_chars])
            word = word[max_chars:]
        candidate = (current + ' ' + word).strip()
        if len(candidate) <= max_chars:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
    if current:
        lines.append(current)
    return lines or [text[:max_chars]]


def _item_label_max() -> int:
    usable    = RECEIPT_WIDTH - 2 * MARGIN
    price_pts = 12 * _char_w(FS)
    gap_pts   = 5
    return _max_chars(FS, usable - price_pts - gap_pts)


# ── Barcode PNG helper ────────────────────────────────────────────────────────

def _make_barcode_png(token: str) -> bytes:
    buf = io.BytesIO()
    Code128(token, writer=ImageWriter()).write(buf, options={
        "module_height": 12.0,
        "write_text": False,
        "quiet_zone": 2.5,
        "background": "white",
        "foreground": "black",
    })
    buf.seek(0)
    return buf.read()


# ── Height calculation (must mirror the render pass) ─────────────────────────

def _calc_height(data: dict) -> float:
    addr      = [l for l in data.get('address_lines', []) if l]
    items     = data.get('items', [])
    usable_pt = RECEIPT_WIDTH - 2 * MARGIN
    co_name   = data.get('company_name', '')
    co_size   = _fit_font(co_name, usable_pt, FSL, 8.0)
    lmax      = _item_label_max()

    h  = 8 * mm                                 # top padding
    h += _line_h(co_size) + 1 * mm              # company name
    h += len(addr) * _line_h(FSS)               # address lines
    if data.get('tin'):
        h += _line_h(FSS)                       # TIN line
    h += 3 * mm                                 # gap
    h += _line_h(FS)                            # Driver row
    h += _line_h(FS)                            # Vehicle row
    h += 4.5 * mm                               # separator
    h += _line_h(FS)                            # Booking # row
    h += _line_h(FS)                            # Service row
    if data.get('table'):
        h += _line_h(FS)                        # Pick-up
    if data.get('room'):
        h += _line_h(FS)                        # Drop-off
    if data.get('customer_name'):
        h += _line_h(FS)
        if data.get('customer_phone'):
            h += _line_h(FS)

    h += 4.5 * mm                               # separator
    h += _line_h(FSS)                           # SERVICES label
    h += _line_h(FSS)                           # column header row

    for item in items:
        qty   = item.get('quantity', 1)
        name  = item.get('name', '')
        cat   = item.get('category', '')
        qty_s = str(int(qty)) if qty == int(qty) else str(qty)
        n     = len(_wrap(f"{qty_s}  {name}", lmax))
        h    += n * _line_h(FS)
        if cat:
            h += _line_h(FSS)

    h += 3 * mm
    if data.get('discount', 0) > 0:
        h += 2 * _line_h(FS)
    h += 2 * mm
    h += _line_h(FSL) + 0.5 * mm               # TOTAL row
    if data.get('payment_method'):
        h += _line_h(FS)
    h += 4.5 * mm                               # separator

    h += 2 * mm
    if data.get('ebm_invoice_number'):
        h += _line_h(FSS)
        h += 1.5 * mm
    h += _line_h(FSM)                           # booking #
    h += _line_h(FSS)                           # timestamp
    h += _line_h(FSS)                           # token line
    h += 3 * mm
    h += _line_h(FSM) + 1 * mm                 # THANK YOU
    h += 5 * mm
    h += 20 * mm                                # barcode image
    h += _line_h(FSS)                           # token text below barcode
    h += _line_h(6.5)                           # scan caption
    h += 12 * mm                                # bottom padding
    return h


# ── PDF renderer ─────────────────────────────────────────────────────────────

def generate_receipt_pdf(data: dict) -> bytes:
    buffer = io.BytesIO()
    height = _calc_height(data)
    c      = canvas.Canvas(buffer, pagesize=(RECEIPT_WIDTH, height))
    W      = RECEIPT_WIDTH
    y      = height - 8 * mm

    usable_pt = W - 2 * MARGIN

    def drop(size, extra=0.0):
        nonlocal y
        y -= (_line_h(size) + extra * mm)

    def center(text, font="Courier-Bold", size=12.0, extra=0.0):
        c.setFont(font, size)
        tw = c.stringWidth(text, font, size)
        c.drawString((W - tw) / 2, y, text)
        drop(size, extra)

    def left_line(text, font="Courier", size=FS):
        c.setFont(font, size)
        c.drawString(MARGIN, y, text)
        drop(size)

    def two_col(ltxt, rtxt, font="Courier", size=FS):
        c.setFont(font, size)
        c.drawString(MARGIN, y, ltxt)
        tw = c.stringWidth(rtxt, font, size)
        c.drawString(W - MARGIN - tw, y, rtxt)
        drop(size)

    def two_col_wrapped(label_lines, rtxt, font="Courier", size=FS):
        tw = c.stringWidth(rtxt, font, size)
        for i, line in enumerate(label_lines):
            c.setFont(font, size)
            c.drawString(MARGIN, y, line)
            if i == 0:
                c.drawString(W - MARGIN - tw, y, rtxt)
            drop(size)

    def separator():
        nonlocal y
        c.setFont("Courier", 7)
        dash = "-" * 44
        tw   = c.stringWidth(dash, "Courier", 7)
        c.drawString((W - tw) / 2, y, dash)
        y -= 4.5 * mm

    # ── HEADER ───────────────────────────────────────────────────────────
    co_name = data.get('company_name', '')
    co_size = _fit_font(co_name, usable_pt, FSL, 8.0)
    center(co_name, "Courier-Bold", co_size, extra=1.0)

    for line in [l for l in data.get('address_lines', []) if l]:
        center(line, "Courier", FSS)

    if data.get('tin'):
        center(f"PIN: {data['tin']}", "Courier", FSS)

    y -= 3 * mm

    # ── DRIVER / VEHICLE ─────────────────────────────────────────────────
    two_col("Driver",  data.get('server')  or '—')
    two_col("Vehicle", data.get('station') or '—')
    separator()

    # ── BOOKING META ─────────────────────────────────────────────────────
    two_col("Booking #", data.get('order_number', 'N/A'))
    two_col("Service",   data.get('service_type', 'Transfer'))
    if data.get('table'):
        two_col("Pick-up", data['table'])
    if data.get('room'):
        two_col("Drop-off", data['room'])
    if data.get('customer_name'):
        two_col("Customer:", data['customer_name'])
        if data.get('customer_phone'):
            two_col("Phone:", data['customer_phone'])

    separator()

    # ── LINE ITEMS ───────────────────────────────────────────────────────
    left_line("SERVICES", font="Courier-Bold", size=FSS)
    two_col("QTY  DESCRIPTION", "AMOUNT", font="Courier", size=FSS)

    lmax = _item_label_max()
    for item in data.get('items', []):
        qty     = item.get('quantity', 1)
        name    = item.get('name', '')
        price   = item.get('total_price', 0.0)
        cat     = item.get('category', '')
        qty_s   = str(int(qty)) if qty == int(qty) else str(qty)
        lines   = _wrap(f"{qty_s}  {name}", lmax)
        two_col_wrapped(lines, f"{price:,.2f}", font="Courier-Bold")
        if cat:
            left_line(f"    {cat.capitalize()}", font="Courier", size=FSS)

    y -= 3 * mm

    # ── SUBTOTALS ────────────────────────────────────────────────────────
    if data.get('discount', 0) > 0:
        two_col("Subtotal:", f"{data['subtotal']:,.2f}")
        two_col("Discount:", f"-{data['discount']:,.2f}")

    y -= 2 * mm

    # ── TOTAL ────────────────────────────────────────────────────────────
    c.setFont("Courier-Bold", FSL)
    c.drawString(MARGIN, y, "TOTAL:")
    total_str = f"{data.get('currency', 'KES')} {data.get('total', 0):,.2f}"
    tw = c.stringWidth(total_str, "Courier-Bold", FSL)
    c.drawString(W - MARGIN - tw, y, total_str)
    drop(FSL, extra=0.5)

    if data.get('payment_method'):
        two_col("Payment", data['payment_method'])

    separator()

    # ── TICKET / FOOTER ──────────────────────────────────────────────────
    if data.get('ebm_invoice_number'):
        center(f"KRA/EBM: {data['ebm_invoice_number']}", "Courier", FSS)
        y -= 1.5 * mm
    center(f">> Booking #: {data.get('ticket_number', 'N/A')} <<", "Courier-Bold", FSM)
    center(data.get('timestamp', ''), "Courier", FSS)

    token = data.get('transaction_token') or f"TXN-{data.get('ticket_number', '?'):06}"
    center(f"TXN TOKEN: {token}", "Courier-Bold", FSS)

    y -= 3 * mm
    center("THANK  YOU!", "Courier-Bold", FSM, extra=1.0)

    # ── BARCODE ──────────────────────────────────────────────────────────
    y -= 5 * mm
    barcode_png = _make_barcode_png(token)

    barcode_w = 64 * mm
    barcode_h = 18 * mm
    c.drawImage(
        ImageReader(io.BytesIO(barcode_png)),
        (W - barcode_w) / 2, y - barcode_h,
        width=barcode_w, height=barcode_h,
        preserveAspectRatio=False,
    )
    y -= barcode_h + 2 * mm
    center(token, "Courier-Bold", FSS)
    y -= 1 * mm
    center("Scan barcode to retrieve soft copy", "Courier", 6.5)

    c.save()
    buffer.seek(0)
    return buffer.getvalue()
