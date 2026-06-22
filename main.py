import os
import uuid
import logging
from fastapi import FastAPI, UploadFile, File, Form
from fastapi.responses import FileResponse, JSONResponse
from pdf2docx import Converter
import fitz  # PyMuPDF

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = FastAPI()

UPLOAD_DIR = "uploads"
OUTPUT_DIR = "outputs"
MAX_PAGES = 300  # hard limit to protect server resources

os.makedirs(UPLOAD_DIR, exist_ok=True)
os.makedirs(OUTPUT_DIR, exist_ok=True)


@app.get("/")
def health_check():
    return {"status": "PDF to Word service is running"}


@app.post("/convert")
async def convert_pdf_to_word(
    file: UploadFile = File(...),
    start_page: int = Form(0),
    end_page: int = Form(None),
):
    unique_id = str(uuid.uuid4())
    pdf_path = os.path.join(UPLOAD_DIR, f"{unique_id}.pdf")
    docx_path = os.path.join(OUTPUT_DIR, f"{unique_id}.docx")

    with open(pdf_path, "wb") as f:
        content = await file.read()
        f.write(content)

    logger.info(f"Saved upload to {pdf_path}")

    try:
        doc = fitz.open(pdf_path)
        total_pages = len(doc)
        sample_text = doc[0].get_text().strip()
        doc.close()
    except Exception as e:
        os.remove(pdf_path)
        return JSONResponse(status_code=400, content={"error": f"Could not read PDF: {e}"})

    # Enforce the 300-page limit
    if total_pages > MAX_PAGES:
        os.remove(pdf_path)
        return JSONResponse(
            status_code=413,
            content={"error": f"This PDF has {total_pages} pages. Maximum allowed is {MAX_PAGES} pages."}
        )

    if not sample_text:
        os.remove(pdf_path)
        return JSONResponse(
            status_code=422,
            content={"error": "This PDF appears to be scanned (image-based). Text-based conversion won't work without OCR."}
        )

    if end_page is None or end_page > total_pages:
        end_page = total_pages

    logger.info(f"Converting pages {start_page} to {end_page} of {total_pages}...")

    try:
        cv = Converter(pdf_path)
        cv.convert(
            docx_path,
            start=start_page,
            end=end_page,
            multi_processing=True,
            cpu_count=os.cpu_count() or 4,
        )
        cv.close()
        logger.info(f"Conversion finished: {docx_path}")

    except Exception as e:
        logger.error(f"Conversion failed: {e}")
        if os.path.exists(pdf_path):
            os.remove(pdf_path)
        return JSONResponse(status_code=500, content={"error": str(e)})

    if os.path.exists(pdf_path):
        os.remove(pdf_path)

    if not os.path.exists(docx_path):
        return JSONResponse(status_code=500, content={"error": "Conversion failed - no output produced"})

    return FileResponse(
        docx_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename="converted.docx"
    )