
# streamlit_app.py  (Advanced Enterprise Version)
import os, io, uuid, tempfile
import streamlit as st
import pandas as pd

from extractor import (
    extract_text_pdf, extract_text_docx, extract_text_image,
    parse_structured_pdf, smart_fields, summarize_text, clean_money
)

st.set_page_config(page_title="Universal Document Extractor", layout="wide")
st.title("📄 Universal Document Extractor – Advanced Enterprise Version")

st.sidebar.header("Settings")
prefer_tables = st.sidebar.checkbox("Prefer PDF Table Extraction", True)
ocr_fallback_pdf = st.sidebar.checkbox("OCR fallback for PDFs", False)
use_llm = st.sidebar.checkbox("Use LLM for better summaries (needs OPENAI_API_KEY)", False)

uploads = st.file_uploader(
    "Upload files (PDF, DOCX, JPG/PNG)", 
    type=["pdf", "docx", "jpg", "jpeg", "png"],
    accept_multiple_files=True
)

if uploads:
    rows = []
    raw_dump = []
    line_items_acc = []

    for f in uploads:
        raw = f.read()
        ext = f.name.split(".")[-1].lower()

        text = ""
        items = []

        try:
            if ext == "pdf":
                if prefer_tables:
                    text, items = parse_structured_pdf(raw, use_ocr=ocr_fallback_pdf)
                else:
                    text = extract_text_pdf(raw, use_ocr=ocr_fallback_pdf)
            elif ext == "docx":
                text = extract_text_docx(raw)
            else:
                text = extract_text_image(raw)
        except Exception as e:
            text = f"ERROR extracting {f.name}: {e}"

        fields = smart_fields(text, items=items)
        summary = summarize_text(text, items=items, use_llm=use_llm)

        row = {
            "file_name": f.name,
            "type": ext.upper(),
            "doc_type": fields.get("doc_type"),
            "date": fields.get("date"),
            "identifier": fields.get("identifier"),
            "vendor": fields.get("vendor"),
            "counterparty": fields.get("counterparty"),
            "subtotal": clean_money(fields.get("subtotal")),
            "tax_total": clean_money(fields.get("tax_total")),
            "grand_total": clean_money(fields.get("grand_total")),
            "currency": fields.get("currency"),
            "summary": summary
        }

        rows.append(row)
        raw_dump.append({"file_name": f.name, "raw_text": text})

        for it in items:
            item_row = {"file_name": f.name}
            item_row.update(it)
            line_items_acc.append(item_row)

    df = pd.DataFrame(rows)
    st.subheader("Extracted Fields")
    edited = st.data_editor(df, use_container_width=True)

    st.subheader("Detected Line Items")
    if line_items_acc:
        st.dataframe(pd.DataFrame(line_items_acc), use_container_width=True)
    else:
        st.caption("No line items found.")

    # Export excel
    with tempfile.TemporaryDirectory() as td:
        path = os.path.join(td, f"extracted_{uuid.uuid4().hex}.xlsx")
        with pd.ExcelWriter(path, engine="xlsxwriter") as writer:
            edited.to_excel(writer, index=False, sheet_name="fields")
            pd.DataFrame(raw_dump).to_excel(writer, index=False, sheet_name="raw_text")
            if line_items_acc:
                pd.DataFrame(line_items_acc).to_excel(writer, index=False, sheet_name="line_items")

        st.download_button("📥 Download Excel", open(path, "rb").read(), "extracted.xlsx")

    # Email draft
    st.subheader("Generated Email Draft")
    company = st.text_input("Your Company Name", "Kothari Consulting LLP")

    subject = "Summary of Extracted Documents"
    body = "Hi Team,\n\nPlease find the summary of the extracted documents:\n\n"

    for r in edited.to_dict(orient="records"):
        body += f"- {r['file_name']} ({r['doc_type']}):\n"
        for key, label in [
            ("date", "Date"),
            ("identifier", "Identifier"),
            ("vendor", "Vendor"),
            ("counterparty", "Counterparty"),
            ("subtotal", "Subtotal"),
            ("tax_total", "Tax Total"),
            ("grand_total", "Grand Total"),
            ("currency", "Currency")
        ]:
            if r.get(key):
                body += f"   • {label}: {r[key]}\n"
        body += f"   • Summary: {r['summary'][:200]}\n\n"

    body += "\nBest Regards,\n" + company
    st.text_area("Email Body", body, height=300)

else:
    st.info("Upload documents to begin extraction.")
