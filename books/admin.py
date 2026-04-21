from django.contrib import admin
from .models import Book, Chapter, BookProgress, DailyLog, ReadingSettings


@admin.register(ReadingSettings)
class ReadingSettingsAdmin(admin.ModelAdmin):
    list_display = ['user', 'reading_mode', 'daily_pages', 'daily_minutes', 'reading_speed']


class ChapterInline(admin.TabularInline):
    model = Chapter
    extra = 0
    fields = ['chapter_number', 'title', 'start_page', 'end_page']


@admin.register(Book)
class BookAdmin(admin.ModelAdmin):
    list_display = ['title', 'author', 'user', 'total_pages', 'status', 'uploaded_at']
    list_filter = ['status', 'uploaded_at']
    search_fields = ['title', 'author', 'user__username']
    inlines = [ChapterInline]


@admin.register(Chapter)
class ChapterAdmin(admin.ModelAdmin):
    list_display = ['book', 'chapter_number', 'title', 'start_page', 'end_page', 'page_count']
    list_filter = ['book']


@admin.register(BookProgress)
class BookProgressAdmin(admin.ModelAdmin):
    list_display = ['user', 'book', 'current_page', 'percentage', 'is_completed', 'started_at']
    list_filter = ['is_completed']


@admin.register(DailyLog)
class DailyLogAdmin(admin.ModelAdmin):
    list_display = ['user', 'book', 'date', 'pages_read', 'start_page', 'end_page']
    list_filter = ['date']
    date_hierarchy = 'date'
