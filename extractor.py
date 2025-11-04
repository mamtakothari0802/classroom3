
# extractor.py
import io, re, os
from typing import List, Tuple, Dict

MONEY_RE = r"(₹|INR|Rs\.?)?\s*([0-9]{1,3}(?:,[0-9]{3})*(?:\.\d{2})?)"

def clean_money(v):
    if not v: return ""
    m = re.search(MONEY_RE, str(v))
    return m.group(2) if m else ""

def upscale(img):
    from PIL import Image
    w,h = img.size
    if max(w,h) < 1200:
        return img.resize((w*2,h*2), Image.LANCZOS)
    return img

def extract_text_image(raw):
    from PIL import Image
    import pytesseract
    img = Image.open(io.BytesIO(raw))
    img = upscale(img)
    return pytesseract.image_to_string(img, config="--oem 3 --psm 6")

def extract_text_docx(raw):
    import docx
    bio = io.BytesIO(raw)
    doc = docx.Document(bio)
    parts = [p.text for p in doc.paragraphs]
    for t in doc.tables:
        for row in t.rows:
            parts.append(" | ".join([c.text for c in row.cells]))
    return "\n".join(parts)

def extract_text_pdf(raw, use_ocr=False):
    import pdfplumber
    txt_all = []
    for page in pdfplumber.open(io.BytesIO(raw)).pages:
        txt = page.extract_text() or ""
        if use_ocr and len(txt.strip()) < 15:
            from PIL import Image
            import pytesseract
            pil = page.to_image(resolution=300).original
            pil = upscale(pil)
            txt = pytesseract.image_to_string(pil)
        txt_all.append(txt)
    return "\n".join(txt_all)

def parse_structured_pdf(raw, use_ocr=False):
    import pdfplumber
    full = []
    items = []
    for page in pdfplumber.open(io.BytesIO(raw)).pages:
        full.append(page.extract_text() or "")
        try:
            tables = page.extract_tables()
            for tb in tables or []:
                header = [(c or "").strip().lower() for c in tb[0]]
                if "qty" in header or "quantity" in header:
                    for row in tb[1:]:
                        it={
                            "description": row[0] if len(row)>0 else "",
                            "qty": row[1] if len(row)>1 else "",
                            "rate": row[2] if len(row)>2 else "",
                            "amount": row[3] if len(row)>3 else "",
                        }
                        items.append(it)
        except:
            pass
    return ("\n".join(full), items)

def smart_fields(text, items=None):
    f = {
        "doc_type":"generic", "identifier":"", "date":"",
        "vendor":"", "counterparty":"", "subtotal":"",
        "tax_total":"", "grand_total":"", "currency":"INR"
    }
    t = text or ""

    # doc type
    if "invoice" in t.lower(): f["doc_type"]="invoice"
    elif "purchase order" in t.lower(): f["doc_type"]="purchase_order"
    elif "statement" in t.lower(): f["doc_type"]="bank_statement"
    elif "receipt" in t.lower(): f["doc_type"]="receipt"
    elif "minutes" in t.lower(): f["doc_type"]="meeting_minutes"

    # identifier
    id_patterns = [
        r"Invoice\s*No[:\s]*([A-Z0-9\-\/]+)",
        r"PO\s*Number[:\s]*([A-Z0-9\-\/]+)",
        r"Bill\s*No[:\s]*([A-Z0-9\-\/]+)"
    ]
    for p in id_patterns:
        m=re.search(p,t,re.I)
        if m: f["identifier"]=m.group(1); break

    # date
    date_patterns=[
        r"(\d{1,2}[-/ ](?:Jan|Feb|Mar|Apr)[a-z]*[-/ ]\d{2,4})",
        r"(\d{1,2}/\d{1,2}/\d{2,4})",
        r"(\d{4}-\d{2}-\d{2})"
    ]
    for p in date_patterns:
        m=re.search(p,t,re.I)
        if m: f["date"]=m.group(1); break

    # vendor / counterparty
    vm=re.search(r"Vendor[:\s]*(.+)",t,re.I)
    if vm: f["vendor"]=vm.group(1).strip()
    cm=re.search(r"(Bill To|Ship To|Client)[:\s]*(.+)",t,re.I)
    if cm: f["counterparty"]=cm.group(2).strip()

    # totals
    g=re.search(r"Grand Total[:\s₹]*([0-9,]+\.\d{2})",t,re.I)
    if g: f["grand_total"]=clean_money(g.group(1))

    tax=re.search(r"(GST|CGST|SGST|IGST)[^\n:]*[:₹]*([0-9,]+\.\d{2})",t,re.I)
    if tax: f["tax_total"]=clean_money(tax.group(2))

    sub=re.search(r"Subtotal[:\s₹]*([0-9,]+\.\d{2})",t,re.I)
    if sub: f["subtotal"]=clean_money(sub.group(1))

    if items:
        try:
            total=0
            for it in items:
                amt=clean_money(it.get("amount",""))
                if amt: total += float(amt.replace(",",""))
            if total and not f["grand_total"]:
                f["grand_total"]=f"{total:,.2f}"
        except:
            pass

    return f

def summarize_text(text, items=None, use_llm=False):
    if use_llm and os.getenv("OPENAI_API_KEY"):
        try:
            from openai import OpenAI
            client=OpenAI(api_key=os.getenv("OPENAI_API_KEY"))
            item_str="\n".join([f"{i.get('description','')} x{i.get('qty','')} = {i.get('amount','')}" for i in items or []])
            prompt=(text[:8000] + "\n\nItems:\n" + item_str)
            r=client.chat.completions.create(
                model="gpt-4o-mini",
                messages=[{"role":"user","content":prompt}]
            )
            return r.choices[0].message.content
        except:
            pass

    lines=[l for l in (text or "").splitlines() if l.strip()]
    return "\n".join(lines[:15])
