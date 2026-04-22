# 📚 ReadWise — AI-Powered Book Tracker

A full Django web app that turns any PDF into a personalised reading plan with AI-detected chapters, daily tracking, and progress analytics.

---

## Features

| Feature | Description |
|---|---|
| 📄 PDF Upload | Upload any PDF book (up to 50 MB) |
| 🤖 AI Chapter Detection | Gemini reads the PDF and detects chapters from TOC or headings |
| 📅 Reading Schedule | Calculates exactly when you'll finish based on your daily goal |
| 📊 Daily Progress Tracking | Log your end page each day; app tracks your streak |
| 🔥 Streak Counter | Visual streak to keep you motivated |
| 📖 Chapter View | See which chapters are done, in-progress, or upcoming |
| 📈 Reading Charts | 30-day bar chart of pages read per day |
| ⚙️ Flexible Settings | Set goal in pages/day OR minutes/day |

---

## Quick Start

### 1. Clone / unzip the project

```bash
cd readwise
```

### 2. Add your Gemini API key (FREE)

Get a free key at **https://aistudio.google.com/app/apikey** — no credit card needed.

```bash
cp .env.example .env
# Edit .env and add your key:
#   GEMINI_API_KEY=AIza...
```

> **Without an API key**, the app still works — chapters are auto-divided into 30-page sections instead of being AI-detected.

### 3. Run setup

```bash
chmod +x setup.sh
./setup.sh
```

This will:
- Create a Python virtual environment
- Install all dependencies
- Run database migrations
- Create an admin superuser (username: `admin`)
- Start the development server at **http://127.0.0.1:8000**

### 4. Manual setup (alternative)

```bash
python3 -m venv venv
source venv/bin/activate           # Windows: venv\Scripts\activate
pip install -r requirements.txt
python manage.py makemigrations
python manage.py migrate
python manage.py runserver
```

---

## How It Works

### AI Chapter Detection (Google Gemini — Free)

1. After upload, the app reads the first 80 pages of your PDF using `pdfplumber`
2. That text is sent to **Gemini 1.5 Flash** (free tier) with a prompt asking it to:
   - Find the Table of Contents if present
   - Detect chapter headings in the text
   - Fall back to logical section divisions if neither is found
3. Gemini returns a JSON array of `{title, start_page, end_page}` objects
4. The app validates/fixes any gaps and saves as `Chapter` records

### Why Gemini 1.5 Flash?
- ✅ **Completely free** via Google AI Studio (generous rate limits)
- ✅ Fast responses (~2–5 seconds)
- ✅ Large context window (handles long PDF text samples)
- ✅ No credit card required

### Reading Schedule Calculation

```
Pages per day  →  set in Settings (pages mode)
                  OR: (minutes × WPM) ÷ words_per_page (minutes mode)

Days remaining →  ceil(pages_left / pages_per_day)
Finish date    →  today + days_remaining
Today's chunk  →  pages [current_page+1 … current_page+pages_per_day]
```

### Daily Progress Flow

1. Dashboard shows today's target chunk for each active book
2. Click **Log Progress** → move slider to end page
3. App records a `DailyLog` and updates `BookProgress.current_page`
4. Tomorrow's chunk auto-updates based on new position

---

## Project Structure

```
readwise/
├── manage.py
├── requirements.txt
├── .env.example
├── setup.sh
├── readwise/
│   ├── settings.py
│   └── urls.py
└── books/
    ├── models.py          ← ReadingSettings, Book, Chapter, BookProgress, DailyLog
    ├── views.py           ← All page views
    ├── urls.py
    ├── forms.py
    ├── utils.py           ← PDF processing + Gemini AI integration
    ├── admin.py
    └── templates/books/
        ├── base.html
        ├── dashboard.html
        ├── upload.html
        ├── book_detail.html
        ├── log_progress.html
        ├── reading_settings.html
        ├── progress_history.html
        ├── login.html
        ├── register.html
        └── delete_confirm.html
```

---

## Environment Variables

| Variable | Required | Description |
|---|---|---|
| `SECRET_KEY` | Yes (prod) | Django secret key |
| `DEBUG` | No | `True` for dev, `False` for prod |
| `GEMINI_API_KEY` | Recommended | Free key from https://aistudio.google.com/app/apikey |

---

## Database Models

```
ReadingSettings  → per-user: reading mode, daily pages/minutes, reading speed
Book             → uploaded PDF with status, title, author, total pages
Chapter          → AI-detected chapters with page ranges
BookProgress     → per-user, per-book current page + completion status
DailyLog         → one record per user per book per day
```

---

## Tech Stack

- **Backend**: Django 4.2, SQLite
- **PDF Processing**: pdfplumber
- **AI**: Google Gemini 1.5 Flash (free tier via `google-generativeai`)
- **Frontend**: Vanilla HTML/CSS/JS, Chart.js, Font Awesome
- **Fonts**: Playfair Display + DM Sans (Google Fonts)

---

## Extending the App

- **Switch to PostgreSQL**: Change `DATABASES` in `settings.py`
- **Add notifications**: Use Django signals + email when reading time arrives
- **Celery for async processing**: Replace `threading` in `utils.py` with Celery tasks
- **Reading notes per chapter**: Add a `ChapterNote` model
- **Export reading stats**: Add a CSV download view