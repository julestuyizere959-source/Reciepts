import os

COMPANY = {
    "name":     os.getenv("COMPANY_NAME",    "DARE RIDES LTD"),
    "address":  os.getenv("COMPANY_ADDRESS", "Westlands, Nairobi"),
    "city":     os.getenv("COMPANY_CITY",    "Nairobi, Kenya"),
    "phone":    os.getenv("COMPANY_PHONE",   "+254 700 000 000"),
    "tin":      os.getenv("COMPANY_TIN",     ""),          # Kenya PIN (11 chars)
    "currency": os.getenv("CURRENCY",        "KES"),
    "tax_rate": float(os.getenv("TAX_RATE",  "0.16")),     # Kenya VAT 16%
    "base_url": os.getenv("BASE_URL",        "http://localhost:8000"),
}

DATABASE_URL = os.getenv("DATABASE_URL", "sqlite:///./receipts.db")
