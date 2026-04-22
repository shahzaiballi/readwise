from django.shortcuts import render, redirect, get_object_or_404
from django.contrib.auth import login, logout, authenticate
from django.contrib.auth.decorators import login_required
from django.contrib.auth.forms import AuthenticationForm
from django.contrib import messages
from django.http import JsonResponse
from django.utils import timezone
from django.db.models import Sum
from datetime import date, timedelta
import json

from .models import Book, Chapter, BookProgress, DailyLog, ReadingSettings
from .forms import BookUploadForm, ReadingSettingsForm, UserRegisterForm
from .utils import process_book_async


# ─── Auth Views ──────────────────────────────────────────────────────────────

def register_view(request):
    if request.user.is_authenticated:
        return redirect('books:dashboard')
    if request.method == 'POST':
        form = UserRegisterForm(request.POST)
        if form.is_valid():
            user = form.save()
            ReadingSettings.objects.create(user=user)
            login(request, user)
            messages.success(request, 'Welcome to ReadWise! Set your reading preferences below.')
            return redirect('books:reading_settings')
    else:
        form = UserRegisterForm()
    return render(request, 'books/register.html', {'form': form})


def login_view(request):
    if request.user.is_authenticated:
        return redirect('books:dashboard')
    if request.method == 'POST':
        form = AuthenticationForm(data=request.POST)
        if form.is_valid():
            login(request, form.get_user())
            return redirect(request.GET.get('next', 'books:dashboard'))
        else:
            messages.error(request, 'Invalid username or password.')
    else:
        form = AuthenticationForm()
    return render(request, 'books/login.html', {'form': form})


def logout_view(request):
    logout(request)
    return redirect('books:login')


# ─── Dashboard ───────────────────────────────────────────────────────────────

@login_required
def dashboard(request):
    user = request.user
    books = Book.objects.filter(user=user)

    try:
        rs = user.reading_settings
        pages_per_day = rs.get_pages_per_day()
    except ReadingSettings.DoesNotExist:
        rs = None
        pages_per_day = 20

    active_items = []
    completed_items = []

    for book in books:
        if book.status != 'ready':
            active_items.append({'book': book, 'processing': True})
            continue

        progress, _ = BookProgress.objects.get_or_create(
            user=user, book=book, defaults={'current_page': 0}
        )

        if progress.is_completed:
            completed_items.append({'book': book, 'progress': progress})
        else:
            today_start = progress.current_page + 1
            today_end = min(progress.current_page + pages_per_day, book.total_pages)
            today_log = DailyLog.objects.filter(user=user, book=book, date=date.today()).first()
            days_remaining = progress.get_days_remaining(pages_per_day)
            expected_end = progress.get_expected_end_date(pages_per_day)

            active_items.append({
                'book': book,
                'progress': progress,
                'today_start': today_start,
                'today_end': today_end,
                'today_log': today_log,
                'days_remaining': days_remaining,
                'expected_end': expected_end,
                'processing': False,
            })

    recent_logs = DailyLog.objects.filter(user=user).select_related('book')[:8]
    total_pages_read = DailyLog.objects.filter(user=user).aggregate(t=Sum('pages_read'))['t'] or 0
    streak = _calculate_streak(user)

    context = {
        'active_items': active_items,
        'completed_items': completed_items,
        'recent_logs': recent_logs,
        'reading_settings': rs,
        'pages_per_day': pages_per_day,
        'total_books': books.count(),
        'completed_count': len(completed_items),
        'total_pages_read': total_pages_read,
        'streak': streak,
        'today': date.today(),
    }
    return render(request, 'books/dashboard.html', context)


def _calculate_streak(user):
    streak = 0
    current = date.today()
    while True:
        if DailyLog.objects.filter(user=user, date=current, pages_read__gt=0).exists():
            streak += 1
            current -= timedelta(days=1)
        else:
            break
    return streak


# ─── Book Upload ─────────────────────────────────────────────────────────────

@login_required
def upload_book(request):
    if request.method == 'POST':
        form = BookUploadForm(request.POST, request.FILES)
        if form.is_valid():
            book = form.save(commit=False)
            book.user = request.user
            book.status = 'processing'
            book.save()
            process_book_async(book.id)
            messages.success(request, f'"{book.title}" uploaded! AI is identifying chapters…')
            return redirect('books:book_detail', pk=book.id)
    else:
        form = BookUploadForm()
    return render(request, 'books/upload.html', {'form': form})


# ─── Book Detail ─────────────────────────────────────────────────────────────

@login_required
def book_detail(request, pk):
    book = get_object_or_404(Book, pk=pk, user=request.user)

    try:
        rs = request.user.reading_settings
        pages_per_day = rs.get_pages_per_day()
    except ReadingSettings.DoesNotExist:
        rs = None
        pages_per_day = 20

    progress = None
    chapters_with_status = []
    today_chunk = None
    days_remaining = None
    expected_end = None
    today_log = None

    if book.status == 'ready':
        progress, _ = BookProgress.objects.get_or_create(
            user=request.user, book=book, defaults={'current_page': 0}
        )

        if not progress.is_completed:
            t_start = progress.current_page + 1
            t_end = min(progress.current_page + pages_per_day, book.total_pages)
            today_chunk = {'start': t_start, 'end': t_end, 'pages': max(0, t_end - t_start + 1)}
            days_remaining = progress.get_days_remaining(pages_per_day)
            expected_end = progress.get_expected_end_date(pages_per_day)

        today_log = DailyLog.objects.filter(
            user=request.user, book=book, date=date.today()
        ).first()

        for chapter in book.chapters.all():
            if progress.current_page >= chapter.end_page:
                status = 'completed'
            elif progress.current_page >= chapter.start_page:
                status = 'in_progress'
            else:
                status = 'unread'
            chapters_with_status.append({'chapter': chapter, 'status': status})

    # Last 30 days chart data
    chart_dates, chart_pages = [], []
    for i in range(29, -1, -1):
        d = date.today() - timedelta(days=i)
        log = DailyLog.objects.filter(user=request.user, book=book, date=d).first()
        chart_dates.append(d.strftime('%b %d'))
        chart_pages.append(log.pages_read if log else 0)

    logs = DailyLog.objects.filter(user=request.user, book=book)[:15]

    context = {
        'book': book,
        'progress': progress,
        'chapters_with_status': chapters_with_status,
        'today_chunk': today_chunk,
        'days_remaining': days_remaining,
        'expected_end': expected_end,
        'pages_per_day': pages_per_day,
        'logs': logs,
        'today_log': today_log,
        'chart_dates': json.dumps(chart_dates),
        'chart_pages': json.dumps(chart_pages),
        'reading_settings': rs,
        'today': date.today(),
    }
    return render(request, 'books/book_detail.html', context)


@login_required
def check_book_status(request, pk):
    """AJAX endpoint for polling book processing status."""
    book = get_object_or_404(Book, pk=pk, user=request.user)
    return JsonResponse({
        'status': book.status,
        'total_pages': book.total_pages,
        'chapters_count': book.chapters.count(),
        'error': book.error_message,
    })


# ─── Log Progress ─────────────────────────────────────────────────────────────

@login_required
def log_progress(request, pk):
    book = get_object_or_404(Book, pk=pk, user=request.user, status='ready')
    progress, _ = BookProgress.objects.get_or_create(
        user=request.user, book=book, defaults={'current_page': 0}
    )

    try:
        pages_per_day = request.user.reading_settings.get_pages_per_day()
    except ReadingSettings.DoesNotExist:
        pages_per_day = 20

    today_log = DailyLog.objects.filter(
        user=request.user, book=book, date=date.today()
    ).first()

    if request.method == 'POST':
        try:
            end_page = int(request.POST.get('end_page', progress.current_page))
        except ValueError:
            end_page = progress.current_page

        end_page = max(progress.current_page, min(end_page, book.total_pages))
        start_page = progress.current_page + 1
        pages_read = end_page - progress.current_page
        notes = request.POST.get('notes', '').strip()

        if pages_read > 0:
            DailyLog.objects.update_or_create(
                user=request.user, book=book, date=date.today(),
                defaults={
                    'start_page': start_page,
                    'end_page': end_page,
                    'pages_read': pages_read,
                    'notes': notes,
                }
            )
            progress.current_page = end_page
            if end_page >= book.total_pages:
                progress.is_completed = True
                progress.completed_at = timezone.now()
                messages.success(request, f'🎉 Congratulations! You finished "{book.title}"!')
            else:
                messages.success(request, f'✅ Logged {pages_read} pages! Keep it up.')
            progress.save()
        else:
            messages.warning(request, 'No new pages to log. Move the end page forward.')

        return redirect('books:book_detail', pk=pk)

    today_start = progress.current_page + 1
    today_end = min(progress.current_page + pages_per_day, book.total_pages)

    context = {
        'book': book,
        'progress': progress,
        'today_log': today_log,
        'pages_per_day': pages_per_day,
        'today_start': today_start,
        'today_end': today_end,
    }
    return render(request, 'books/log_progress.html', context)


# ─── Reading Settings ────────────────────────────────────────────────────────

@login_required
def reading_settings(request):
    try:
        settings_obj = request.user.reading_settings
    except ReadingSettings.DoesNotExist:
        settings_obj = ReadingSettings(user=request.user)

    if request.method == 'POST':
        form = ReadingSettingsForm(request.POST, instance=settings_obj)
        if form.is_valid():
            obj = form.save(commit=False)
            obj.user = request.user
            obj.save()
            messages.success(request, 'Reading preferences saved!')
            return redirect('books:dashboard')
    else:
        form = ReadingSettingsForm(instance=settings_obj)

    return render(request, 'books/reading_settings.html', {
        'form': form,
        'settings_obj': settings_obj,
    })


# ─── Progress History ─────────────────────────────────────────────────────────

@login_required
def progress_history(request):
    user = request.user
    logs = DailyLog.objects.filter(user=user).select_related('book').order_by('-date')

    week_ago = date.today() - timedelta(days=7)
    weekly_pages = DailyLog.objects.filter(
        user=user, date__gte=week_ago
    ).aggregate(t=Sum('pages_read'))['t'] or 0

    total_pages_read = DailyLog.objects.filter(user=user).aggregate(t=Sum('pages_read'))['t'] or 0

    chart_dates, chart_pages = [], []
    for i in range(29, -1, -1):
        d = date.today() - timedelta(days=i)
        day_pages = DailyLog.objects.filter(user=user, date=d).aggregate(
            t=Sum('pages_read')
        )['t'] or 0
        chart_dates.append(d.strftime('%b %d'))
        chart_pages.append(day_pages)

    context = {
        'logs': logs,
        'weekly_pages': weekly_pages,
        'total_pages_read': total_pages_read,
        'chart_dates': json.dumps(chart_dates),
        'chart_pages': json.dumps(chart_pages),
        'streak': _calculate_streak(user),
    }
    return render(request, 'books/progress_history.html', context)


# ─── Delete Book ──────────────────────────────────────────────────────────────

@login_required
def delete_book(request, pk):
    book = get_object_or_404(Book, pk=pk, user=request.user)
    if request.method == 'POST':
        title = book.title
        try:
            book.file.delete(save=False)
        except Exception:
            pass
        book.delete()
        messages.success(request, f'"{title}" has been deleted.')
        return redirect('books:dashboard')
    return render(request, 'books/delete_confirm.html', {'book': book})
# ─── PDF Reader ───────────────────────────────────────────────────────────────

@login_required
def read_book(request, pk):
    """PDF reader — shows today's allowed pages rendered as images."""
    book = get_object_or_404(Book, pk=pk, user=request.user, status='ready')
    progress, _ = BookProgress.objects.get_or_create(
        user=request.user, book=book, defaults={'current_page': 0}
    )

    try:
        pages_per_day = request.user.reading_settings.get_pages_per_day()
    except ReadingSettings.DoesNotExist:
        pages_per_day = 20

    # Determine today's reading range
    start_page = progress.current_page + 1
    end_page = min(progress.current_page + pages_per_day, book.total_pages)

    # Allow ?page=N to jump within today's range
    try:
        current_page = int(request.GET.get('page', start_page))
    except ValueError:
        current_page = start_page

    # Clamp to today's allowed range
    current_page = max(start_page, min(current_page, end_page))

    context = {
        'book': book,
        'progress': progress,
        'start_page': start_page,
        'end_page': end_page,
        'current_page': current_page,
        'pages_per_day': pages_per_day,
        'prev_page': current_page - 1 if current_page > start_page else None,
        'next_page': current_page + 1 if current_page < end_page else None,
        'total_in_session': end_page - start_page + 1,
        'page_in_session': current_page - start_page + 1,
    }
    return render(request, 'books/reader.html', context)


@login_required
def reader_page_image(request, pk, page_number):
    """AJAX endpoint: returns a single PDF page as a base64 PNG image."""
    from django.http import JsonResponse
    from .utils import extract_page_as_image

    book = get_object_or_404(Book, pk=pk, user=request.user, status='ready')
    progress, _ = BookProgress.objects.get_or_create(
        user=request.user, book=book, defaults={'current_page': 0}
    )

    try:
        pages_per_day = request.user.reading_settings.get_pages_per_day()
    except ReadingSettings.DoesNotExist:
        pages_per_day = 20

    allowed_start = progress.current_page + 1
    allowed_end = min(progress.current_page + pages_per_day, book.total_pages)

    # Security: only serve pages in today's allowed range
    if not (allowed_start <= page_number <= allowed_end):
        return JsonResponse({'error': 'Page not in today\'s reading range'}, status=403)

    image_b64 = extract_page_as_image(book.file.path, page_number, dpi=150)
    if image_b64 is None:
        return JsonResponse({'error': 'Could not render page'}, status=500)

    return JsonResponse({'image': image_b64, 'page': page_number})
