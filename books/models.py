from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone
import math


class ReadingSettings(models.Model):
    READING_MODE_CHOICES = [
        ('pages', 'Pages per Day'),
        ('minutes', 'Minutes per Day'),
    ]

    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='reading_settings')
    reading_mode = models.CharField(max_length=10, choices=READING_MODE_CHOICES, default='pages')
    daily_pages = models.PositiveIntegerField(default=20)
    daily_minutes = models.PositiveIntegerField(default=30)
    reading_speed = models.PositiveIntegerField(default=250, help_text="Words per minute")
    words_per_page = models.PositiveIntegerField(default=250, help_text="Avg words per page")
    preferred_time = models.TimeField(default='20:00')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.user.username}'s Reading Settings"

    def get_pages_per_day(self):
        if self.reading_mode == 'pages':
            return self.daily_pages
        # Convert minutes to pages
        pages = (self.daily_minutes * self.reading_speed) // self.words_per_page
        return max(1, pages)

    def get_reading_time_display(self):
        if self.reading_mode == 'pages':
            minutes = (self.daily_pages * self.words_per_page) // self.reading_speed
            return f"{self.daily_pages} pages (~{minutes} min)"
        return f"{self.daily_minutes} minutes"


class Book(models.Model):
    STATUS_CHOICES = [
        ('processing', 'Processing'),
        ('ready', 'Ready'),
        ('error', 'Error'),
    ]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='books')
    title = models.CharField(max_length=500)
    author = models.CharField(max_length=300, blank=True)
    file = models.FileField(upload_to='books/')
    total_pages = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='processing')
    error_message = models.TextField(blank=True)
    uploaded_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-uploaded_at']

    def __str__(self):
        return self.title

    def get_progress_for_user(self, user):
        try:
            return self.book_progress.get(user=user)
        except BookProgress.DoesNotExist:
            return None

    @property
    def chapter_count(self):
        return self.chapters.count()


class Chapter(models.Model):
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='chapters')
    title = models.CharField(max_length=500)
    chapter_number = models.PositiveIntegerField()
    start_page = models.PositiveIntegerField()
    end_page = models.PositiveIntegerField()

    class Meta:
        ordering = ['chapter_number']

    def __str__(self):
        return f"{self.book.title} - {self.title}"

    @property
    def page_count(self):
        return self.end_page - self.start_page + 1


class BookProgress(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='book_progresses')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='book_progress')
    current_page = models.PositiveIntegerField(default=0)
    is_completed = models.BooleanField(default=False)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ['user', 'book']

    def __str__(self):
        return f"{self.user.username} - {self.book.title} ({self.current_page}/{self.book.total_pages})"

    @property
    def percentage(self):
        if self.book.total_pages > 0:
            return round((self.current_page / self.book.total_pages) * 100, 1)
        return 0

    @property
    def pages_remaining(self):
        return max(0, self.book.total_pages - self.current_page)

    def get_days_remaining(self, pages_per_day):
        if pages_per_day <= 0:
            return None
        return math.ceil(self.pages_remaining / pages_per_day)

    def get_expected_end_date(self, pages_per_day):
        from datetime import date, timedelta
        days = self.get_days_remaining(pages_per_day)
        if days is None:
            return None
        return date.today() + timedelta(days=days)

    def get_current_chapter(self):
        for chapter in self.book.chapters.all():
            if chapter.start_page <= self.current_page <= chapter.end_page:
                return chapter
        return None


class DailyLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='daily_logs')
    book = models.ForeignKey(Book, on_delete=models.CASCADE, related_name='daily_logs')
    date = models.DateField(default=timezone.localdate)
    pages_read = models.PositiveIntegerField(default=0)
    start_page = models.PositiveIntegerField(default=1)
    end_page = models.PositiveIntegerField(default=1)
    notes = models.TextField(blank=True)
    logged_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-date']
        unique_together = ['user', 'book', 'date']

    def __str__(self):
        return f"{self.user.username} - {self.book.title} - {self.date} ({self.pages_read} pages)"
