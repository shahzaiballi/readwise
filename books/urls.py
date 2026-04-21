from django.urls import path
from . import views

app_name = 'books'

urlpatterns = [
    # Auth
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('register/', views.register_view, name='register'),

    # Core
    path('', views.dashboard, name='dashboard'),
    path('upload/', views.upload_book, name='upload_book'),
    path('settings/', views.reading_settings, name='reading_settings'),
    path('history/', views.progress_history, name='progress_history'),

    # Book-specific
    path('book/<int:pk>/', views.book_detail, name='book_detail'),
    path('book/<int:pk>/log/', views.log_progress, name='log_progress'),
    path('book/<int:pk>/status/', views.check_book_status, name='check_book_status'),
    path('book/<int:pk>/delete/', views.delete_book, name='delete_book'),
]
