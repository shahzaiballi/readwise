import pdfplumber
import fitz          # PyMuPDF — reliable cross-platform PDF renderer
import json
import re
import threading
import time
import base64
from django.conf import settings

# Free-tier Gemini models tried in order — first one that works wins
GEMINI_MODELS_TO_TRY = [
    "gemini-1.5-flash",
    "gemini-1.5-flash-8b",
    "gemini-2.0-flash-lite",
    "gemini-1.5-pro",
]


# ── PDF info extraction ───────────────────────────────────────────────────────

def extract_pdf_info(file_path):
    """
    Return (total_pages, text_sample).
    Always grabs the first 20 pages in full (TOC lives here),
    then includes pages 20-80 only when they look like chapter headings.
    """
    with pdfplumber.open(file_path) as pdf:
        total_pages   = len(pdf.pages)
        text_sample   = ""
        pages_to_scan = min(80, total_pages)

        for i in range(pages_to_scan):
            try:
                page_text = pdf.pages[i].extract_text() or ""
                if not page_text.strip():
                    continue

                if i < 20:
                    text_sample += f"\n=== PAGE {i+1} ===\n{page_text[:800]}\n"
                else:
                    lines = page_text.split("\n")
                    if any(
                        re.match(
                            r'^\s*(chapter|part|section|unit|lesson|appendix|\d+[\.\)])',
                            l.strip(), re.IGNORECASE
                        ) and len(l.strip()) < 100
                        for l in lines[:10]
                    ):
                        text_sample += f"\n=== PAGE {i+1} ===\n{page_text[:400]}\n"
            except Exception:
                pass

    return total_pages, text_sample


# ── Page image rendering (PyMuPDF) ───────────────────────────────────────────

def extract_page_as_image(file_path, page_number, dpi=150):
    """
    Render a single PDF page as a base64-encoded PNG using PyMuPDF.
    page_number is 1-indexed. Returns base64 string or None on failure.

    PyMuPDF (fitz) is fully self-contained — no system pdfium/poppler needed.
    pdfplumber's to_image() requires a system pdfium binary and fails with
    'PDFium: Data format error' on many PDFs. This replaces that approach.
    """
    try:
        doc  = fitz.open(file_path)
        page = doc[page_number - 1]                        # 0-indexed

        # Scale matrix: PDF default is 72 DPI, so dpi/72 = scale factor
        scale = dpi / 72.0
        mat   = fitz.Matrix(scale, scale)

        pix       = page.get_pixmap(matrix=mat, alpha=False)
        img_bytes = pix.tobytes("png")
        doc.close()

        return base64.b64encode(img_bytes).decode('utf-8')

    except Exception as e:
        print(f"[ReadWise] Page render failed for page {page_number}: {e}")
        return None


# ── Gemini AI chapter detection ───────────────────────────────────────────────

def detect_chapters_with_ai(text_sample, total_pages, book_title):
    api_key = getattr(settings, 'GEMINI_API_KEY', None)
    if not api_key:
        print("[ReadWise] No GEMINI_API_KEY — using default chapter detection.")
        return create_default_chapters(total_pages)

    try:
        from google import genai
        from google.genai import types
        client = genai.Client(api_key=api_key)
    except Exception as e:
        print(f"[ReadWise] Gemini client init failed: {e}")
        return create_default_chapters(total_pages)

    sample = text_sample[:5000]
    prompt = f"""Analyze this PDF book and identify its chapters/sections.

Book: "{book_title}" ({total_pages} pages total)

PRIORITY: Look for a Table of Contents first — it lists chapter names and page numbers.
If no TOC, detect chapter headings like "Chapter 1", "PART I", numbered sections, etc.

PDF text (pages marked === PAGE N ===):
{sample}

RULES:
- First chapter starts at page 1, last ends at page {total_pages}
- No gaps or overlaps between chapters
- 3 to 50 chapters maximum
- Use ACTUAL chapter names from the book

Return ONLY a JSON array, no markdown, no extra text:
[
  {{"title": "Introduction", "start_page": 1, "end_page": 12}},
  {{"title": "Chapter 1: Getting Started", "start_page": 13, "end_page": 45}}
]"""

    last_error = None
    for model_name in GEMINI_MODELS_TO_TRY:
        try:
            print(f"[ReadWise] Trying {model_name}…")
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.1,
                    max_output_tokens=2048,
                ),
            )
            text = response.text.strip()
            print(f"[ReadWise] {model_name} responded ({len(text)} chars)")

            text = re.sub(r'```json\s*', '', text)
            text = re.sub(r'```\s*', '', text).strip()

            match = re.search(r'\[.*\]', text, re.DOTALL)
            if not match:
                print(f"[ReadWise] {model_name}: no JSON array found, trying next.")
                continue

            chapters = json.loads(match.group(0))
            if not chapters:
                print(f"[ReadWise] {model_name}: empty list, trying next.")
                continue

            print(f"[ReadWise] ✅ {model_name} detected {len(chapters)} chapters.")
            return validate_and_fix_chapters(chapters, total_pages)

        except Exception as e:
            err = str(e)
            last_error = err

            if any(x in err for x in ['429', 'RESOURCE_EXHAUSTED', 'quota', 'rate']):
                print(f"[ReadWise] {model_name}: quota hit — trying next model.")
                time.sleep(2)
                continue

            if any(x in err for x in ['401', 'UNAUTHENTICATED', 'API_KEY']):
                print(f"[ReadWise] API key error — check GEMINI_API_KEY in .env")
                break

            print(f"[ReadWise] {model_name} error: {type(e).__name__}: {e}")
            continue

    print(f"[ReadWise] All Gemini models failed. Last error: {last_error}")
    print("[ReadWise] Falling back to 30-page sections.")
    return create_default_chapters(total_pages)


def validate_and_fix_chapters(chapters, total_pages):
    if not chapters:
        return create_default_chapters(total_pages)

    chapters.sort(key=lambda x: x.get('start_page', 0))
    chapters[0]['start_page'] = 1

    for i in range(len(chapters) - 1):
        curr, nxt = chapters[i], chapters[i + 1]
        if curr.get('end_page', 0) + 1 < nxt.get('start_page', 0):
            curr['end_page'] = nxt['start_page'] - 1
        elif curr.get('end_page', 0) >= nxt.get('start_page', 0):
            curr['end_page'] = nxt['start_page'] - 1

    chapters[-1]['end_page'] = total_pages
    return [c for c in chapters if c.get('start_page', 1) <= c.get('end_page', 0)]


def create_default_chapters(total_pages, pages_per_section=30):
    chapters, page, n = [], 1, 1
    while page <= total_pages:
        end = min(page + pages_per_section - 1, total_pages)
        chapters.append({'title': f'Section {n}', 'start_page': page, 'end_page': end})
        page = end + 1
        n   += 1
    return chapters


# ── Background book processing ────────────────────────────────────────────────

def process_book_async(book_id):
    t = threading.Thread(target=_process_book, args=(book_id,))
    t.daemon = True
    t.start()


def _process_book(book_id):
    import os
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'readwise.settings')

    try:
        from books.models import Book, Chapter

        book = Book.objects.get(id=book_id)
        print(f"[ReadWise] Processing '{book.title}' (ID={book_id})…")

        total_pages, text_sample = extract_pdf_info(book.file.path)
        book.total_pages = total_pages
        book.save(update_fields=['total_pages'])
        print(f"[ReadWise] {total_pages} pages extracted, {len(text_sample)} chars sampled.")

        chapters_data = detect_chapters_with_ai(text_sample, total_pages, book.title)

        Chapter.objects.filter(book=book).delete()
        for i, cd in enumerate(chapters_data, 1):
            Chapter.objects.create(
                book=book,
                title=cd.get('title', f'Chapter {i}'),
                chapter_number=i,
                start_page=cd['start_page'],
                end_page=cd['end_page'],
            )

        book.status = 'ready'
        book.save(update_fields=['status'])
        print(f"[ReadWise] ✅ Done: {len(chapters_data)} chapters saved.")

    except Exception as e:
        print(f"[ReadWise] ❌ Processing error: {type(e).__name__}: {e}")
        try:
            from books.models import Book
            b = Book.objects.get(id=book_id)
            b.status = 'error'
            b.error_message = str(e)
            b.save(update_fields=['status', 'error_message'])
        except Exception as ie:
            print(f"[ReadWise] Could not save error state: {ie}")