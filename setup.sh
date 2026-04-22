#!/bin/bash
set -e

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  📚  ReadWise — AI Book Tracker Setup"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 1. Create virtual environment
if [ ! -d "venv" ]; then
  echo "→ Creating virtual environment..."
  python3 -m venv venv
fi

# 2. Activate venv
source venv/bin/activate

# 3. Install dependencies
echo "→ Installing dependencies..."
pip install -q -r requirements.txt

# 4. Create .env file if it doesn't exist
if [ ! -f ".env" ]; then
  echo "→ Creating .env file from template..."
  cp .env.example .env
  echo ""
  echo "⚠️  ACTION REQUIRED:"
  echo "   Open .env and add your GEMINI_API_KEY"
  echo "   Get a FREE key at: https://aistudio.google.com/app/apikey"
  echo "   (Without it, chapters will be auto-divided into 30-page sections)"
  echo ""
fi

# 5. Run migrations
echo "→ Running database migrations..."
python manage.py makemigrations
python manage.py migrate

# 6. Create media directory
mkdir -p media/books

# 7. Create superuser
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  Create admin superuser (for /admin panel)"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
python manage.py createsuperuser --noinput \
  --username admin \
  --email admin@readwise.local 2>/dev/null || true

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo "  ✅  Setup complete!"
echo ""
echo "  → App URL : http://127.0.0.1:8000"
echo "  → Admin   : http://127.0.0.1:8000/admin"
echo "  → Get free Gemini key: https://aistudio.google.com/app/apikey"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo ""

# 8. Start server
python manage.py runserver