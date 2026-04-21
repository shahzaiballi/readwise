import pdfplumber
import anthropic
import json
import re
import threading
import math
from django.conf import settings


def extract_pdf_info(file_path):
    """Extract total page count and text sample from PDF."""
    with pdfplumber.open(file_path) as pdf:
        total_pages = len(pdf.pages)
        text_sample = ""
        pages_to_sample = min(80, total_pages)

        for i in range(pages_to_sample):
            try:
                page_text = pdf.pages[i].extract_text()
                if page_text:
                    # Include page number markers so AI can identify page ranges
                    text_sample += f"\n=== PAGE {i + 1} ===\n{page_text[:600]}\n"
            except Exception:
                pass

    return total_pages, text_sample


def detect_chapters_with_ai(text_sample, total_pages, book_title):
    """Use Claude AI to detect chapters in the book."""
    api_key = getattr(settings, 'ANTHROPIC_API_KEY', None)

    if not api_key:
        print("No Anthropic API key found, using default chapter detection.")
        return create_default_chapters(total_pages)

    try:
        client = anthropic.Anthropic(api_key=api_key)

        # Limit sample size to avoid token issues
        sample = text_sample[:7000] if len(text_sample) > 7000 else text_sample

        prompt = f"""You are analyzing a PDF book to identify its chapter structure.

Book Title: "{book_title}"
Total Pages: {total_pages}

Below is the text extracted from the first portion of the PDF (each page is marked with === PAGE N ===):

{sample}

YOUR TASK:
Analyze this text and identify the chapters or major sections of this book.

DETECTION STRATEGY (in priority order):
1. If you find a Table of Contents, extract chapter titles and their page numbers from it
2. If no TOC, look for chapter headings in the text (e.g., "Chapter 1", "CHAPTER ONE", "Part I", numbered sections)
3. If no clear chapters, divide into logical sections of ~25-35 pages each

CRITICAL RULES:
- The first chapter MUST start at page 1
- The last chapter MUST end at page {total_pages}
- No gaps between chapters (end_page of chapter N must be exactly start_page of chapter N+1 minus 1)
- No overlapping pages
- Minimum 3 chapters, maximum 50 chapters
- Each chapter title should be descriptive and specific

Return ONLY a valid JSON array with NO other text, markdown, or explanation:
[
  {{"title": "Front Matter / Introduction", "start_page": 1, "end_page": 15}},
  {{"title": "Chapter 1: The Beginning", "start_page": 16, "end_page": 45}},
  {{"title": "Chapter 2: Rising Action", "start_page": 46, "end_page": 89}},
  {{"title": "Conclusion", "start_page": 90, "end_page": {total_pages}}}
]"""

        message = client.messages.create(
            model="claude-sonnet-4-20250514",
            max_tokens=2000,
            messages=[{"role": "user", "content": prompt}]
        )

        response_text = message.content[0].text.strip()

        # Strip markdown code fences if present
        response_text = re.sub(r'```json\s*', '', response_text)
        response_text = re.sub(r'```\s*', '', response_text)
        response_text = response_text.strip()

        # Extract JSON array from response
        match = re.search(r'\[.*\]', response_text, re.DOTALL)
        if match:
            response_text = match.group(0)

        chapters = json.loads(response_text)
        chapters = validate_and_fix_chapters(chapters, total_pages)
        return chapters

    except Exception as e:
        print(f"AI chapter detection failed: {e}. Falling back to default chapters.")
        return create_default_chapters(total_pages)


def validate_and_fix_chapters(chapters, total_pages):
    """Validate and fix chapter data to ensure consistency."""
    if not chapters:
        return create_default_chapters(total_pages)

    # Sort by start_page
    chapters.sort(key=lambda x: x.get('start_page', 0))

    # Ensure first chapter starts at 1
    chapters[0]['start_page'] = 1

    # Fix any gaps or overlaps
    for i in range(len(chapters) - 1):
        curr = chapters[i]
        nxt = chapters[i + 1]
        # Ensure no gap
        if curr.get('end_page', 0) + 1 < nxt.get('start_page', 0):
            curr['end_page'] = nxt['start_page'] - 1

    # Ensure last chapter ends at total_pages
    chapters[-1]['end_page'] = total_pages

    # Remove any chapters with invalid page ranges
    chapters = [c for c in chapters if c.get('start_page', 0) <= c.get('end_page', 0)]

    if not chapters:
        return create_default_chapters(total_pages)

    return chapters


def create_default_chapters(total_pages, pages_per_section=30):
    """Create default chapter structure when AI detection fails or no API key."""
    chapters = []
    chapter_num = 1
    current_page = 1

    while current_page <= total_pages:
        end_page = min(current_page + pages_per_section - 1, total_pages)
        chapters.append({
            'title': f'Section {chapter_num}',
            'start_page': current_page,
            'end_page': end_page,
        })
        current_page = end_page + 1
        chapter_num += 1

    return chapters


def process_book_async(book_id):
    """Kick off book processing in a background daemon thread."""
    thread = threading.Thread(target=_process_book, args=(book_id,))
    thread.daemon = True
    thread.start()


def _process_book(book_id):
    """Internal: process book PDF and save chapters (runs in background thread)."""
    import django
    import os
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'readwise.settings')

    try:
        from books.models import Book, Chapter

        book = Book.objects.get(id=book_id)
        file_path = book.file.path

        # Step 1: Extract PDF info
        total_pages, text_sample = extract_pdf_info(file_path)
        book.total_pages = total_pages
        book.save(update_fields=['total_pages'])

        # Step 2: Detect chapters with AI
        chapters_data = detect_chapters_with_ai(text_sample, total_pages, book.title)

        # Step 3: Create Chapter records
        Chapter.objects.filter(book=book).delete()
        for i, chapter_data in enumerate(chapters_data, 1):
            Chapter.objects.create(
                book=book,
                title=chapter_data.get('title', f'Chapter {i}'),
                chapter_number=i,
                start_page=chapter_data['start_page'],
                end_page=chapter_data['end_page'],
            )

        book.status = 'ready'
        book.save(update_fields=['status'])

    except Exception as e:
        print(f"Book processing error: {e}")
        try:
            from books.models import Book
            book = Book.objects.get(id=book_id)
            book.status = 'error'
            book.error_message = str(e)
            book.save(update_fields=['status', 'error_message'])
        except Exception as inner_e:
            print(f"Could not save error state: {inner_e}")
