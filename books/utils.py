import pdfplumber
import json
import re
import threading
import time
from django.conf import settings

# Stable models first (free-tier friendly)
GEMINI_MODELS_TO_TRY = [
    "models/gemini-flash-lite-latest",
    "models/gemini-flash-latest",
    "models/gemini-2.5-flash",
]

# Retry config
_TRANSIENT_RETRIES = 2
_RETRY_DELAY = 6
_SWITCH_DELAY = 3


# ---------------- PDF EXTRACTION ---------------- #

def extract_pdf_info(file_path):
    with pdfplumber.open(file_path) as pdf:
        total_pages = len(pdf.pages)
        text_sample = ""
        pages_to_scan = min(60, total_pages)

        for i in range(pages_to_scan):
            try:
                page_text = pdf.pages[i].extract_text() or ""
                if not page_text.strip():
                    continue

                if i < 20:
                    text_sample += f"\n=== PAGE {i+1} ===\n{page_text[:700]}\n"
                else:
                    lines = page_text.split("\n")
                    for l in lines[:8]:
                        if re.search(r'(chapter|part|section|\d+[\.\)])', l, re.I):
                            text_sample += f"\n=== PAGE {i+1} ===\n{page_text[:300]}\n"
                            break
            except:
                continue

    return total_pages, text_sample


# ---------------- GEMINI CALL ---------------- #

def _call_gemini(client, model, prompt):
    from google.genai import types

    res = client.models.generate_content(
        model=model,
        contents=prompt,
        config=types.GenerateContentConfig(
            temperature=0.1,
            max_output_tokens=900,
        ),
    )
    return res.text.strip()


# ---------------- PARSING ---------------- #

def extract_json_array(text):
    text = re.sub(r'```json|```', '', text).strip()

    # direct parse
    try:
        data = json.loads(text)
        if isinstance(data, list):
            return data
    except:
        pass

    # extract array
    match = re.search(r'\[\s*{.*?}\s*\]', text, re.DOTALL)
    if match:
        try:
            return json.loads(match.group(0))
        except:
            pass

    return None


def fallback_parse(text, total_pages):
    lines = text.split("\n")
    chapters = []
    page = 1

    for line in lines:
        if re.search(r'(chapter|part|section)', line, re.I):
            chapters.append({
                "title": line.strip()[:80],
                "start_page": page,
                "end_page": min(page + 20, total_pages)
            })
            page += 20

    return chapters


# ---------------- AI DETECTION ---------------- #

def detect_chapters_with_ai(text_sample, total_pages, book_title):
    api_key = getattr(settings, "GEMINI_API_KEY", None)
    if not api_key:
        return create_default_chapters(total_pages)

    from google import genai
    client = genai.Client(api_key=api_key)

    sample = text_sample[:2500]

    prompt = f"""
Analyze this book and return chapters.

Book: "{book_title}" ({total_pages} pages)

Use TOC if present, otherwise detect chapter headings.

Return ONLY JSON:
[
  {{"title": "Chapter 1", "start_page": 1, "end_page": 10}}
]

TEXT:
{sample}
"""

    last_error = None

    for model in GEMINI_MODELS_TO_TRY:
        for attempt in range(_TRANSIENT_RETRIES + 1):
            try:
                print(f"[AI] {model} attempt {attempt+1}")
                time.sleep(2)

                response = _call_gemini(client, model, prompt)

                print(f"[AI] response len={len(response)}")

                chapters = extract_json_array(response)

                if not chapters:
                    chapters = fallback_parse(response, total_pages)

                if chapters:
                    print(f"[AI] success ({len(chapters)} chapters)")
                    return validate_and_fix_chapters(chapters, total_pages)

                print("[AI] parse failed, trying next model")
                break

            except Exception as e:
                err = str(e)
                last_error = err

                if "401" in err or "API_KEY" in err:
                    print("[AI] API key issue")
                    return create_default_chapters(total_pages)

                if any(x in err for x in ["503", "500", "UNAVAILABLE"]):
                    if attempt < _TRANSIENT_RETRIES:
                        print("[AI] retrying...")
                        time.sleep(_RETRY_DELAY)
                        continue
                    break

                if any(x in err for x in ["429", "quota", "rate"]):
                    print("[AI] rate limited")
                    time.sleep(_SWITCH_DELAY)
                    break

                break

    print("[AI] all models failed:", last_error)
    return create_default_chapters(total_pages)


# ---------------- VALIDATION ---------------- #

def validate_and_fix_chapters(chapters, total_pages):
    if not chapters:
        return create_default_chapters(total_pages)

    chapters.sort(key=lambda x: x.get("start_page", 0))
    chapters[0]["start_page"] = 1

    for i in range(len(chapters)-1):
        curr = chapters[i]
        nxt = chapters[i+1]

        if curr["end_page"] >= nxt["start_page"]:
            curr["end_page"] = nxt["start_page"] - 1

    chapters[-1]["end_page"] = total_pages

    return [
        c for c in chapters
        if c["start_page"] >= 1 and c["end_page"] >= c["start_page"]
    ]


def create_default_chapters(total_pages, step=30):
    chapters = []
    page = 1
    i = 1

    while page <= total_pages:
        end = min(page + step - 1, total_pages)
        chapters.append({
            "title": f"Section {i}",
            "start_page": page,
            "end_page": end
        })
        page = end + 1
        i += 1

    return chapters


# ---------------- IMAGE ---------------- #

def extract_page_as_image(file_path, page_number, dpi=150):
    import base64, io

    try:
        with pdfplumber.open(file_path) as pdf:
            img = pdf.pages[page_number-1].to_image(resolution=dpi)
            buf = io.BytesIO()
            img.save(buf, format="PNG")
            return base64.b64encode(buf.getvalue()).decode()
    except:
        return None


# ---------------- ASYNC ---------------- #

def process_book_async(book_id):
    t = threading.Thread(target=_process_book, args=(book_id,))
    t.daemon = True
    t.start()


def _process_book(book_id):
    import os
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'readwise.settings')

    from books.models import Book, Chapter

    try:
        book = Book.objects.get(id=book_id)

        total_pages, text_sample = extract_pdf_info(book.file.path)
        book.total_pages = total_pages
        book.save(update_fields=["total_pages"])

        chapters = detect_chapters_with_ai(text_sample, total_pages, book.title)

        Chapter.objects.filter(book=book).delete()

        for i, c in enumerate(chapters, 1):
            Chapter.objects.create(
                book=book,
                title=c.get("title", f"Chapter {i}"),
                chapter_number=i,
                start_page=c["start_page"],
                end_page=c["end_page"],
            )

        book.status = "ready"
        book.save(update_fields=["status"])

        print(f"[DONE] {len(chapters)} chapters")

    except Exception as e:
        print("[ERROR]", e)