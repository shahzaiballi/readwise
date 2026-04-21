from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import Book, ReadingSettings, DailyLog


class UserRegisterForm(UserCreationForm):
    email = forms.EmailField(required=True, widget=forms.EmailInput(attrs={
        'class': 'form-input', 'placeholder': 'your@email.com'
    }))
    first_name = forms.CharField(max_length=100, widget=forms.TextInput(attrs={
        'class': 'form-input', 'placeholder': 'First Name'
    }))
    last_name = forms.CharField(max_length=100, required=False, widget=forms.TextInput(attrs={
        'class': 'form-input', 'placeholder': 'Last Name (optional)'
    }))

    class Meta:
        model = User
        fields = ['username', 'first_name', 'last_name', 'email', 'password1', 'password2']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-input', 'placeholder': 'Username'}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['password1'].widget.attrs.update({'class': 'form-input', 'placeholder': 'Password'})
        self.fields['password2'].widget.attrs.update({'class': 'form-input', 'placeholder': 'Confirm Password'})

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data['email']
        user.first_name = self.cleaned_data['first_name']
        user.last_name = self.cleaned_data.get('last_name', '')
        if commit:
            user.save()
        return user


class BookUploadForm(forms.ModelForm):
    class Meta:
        model = Book
        fields = ['title', 'author', 'file']
        widgets = {
            'title': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. Atomic Habits',
            }),
            'author': forms.TextInput(attrs={
                'class': 'form-input',
                'placeholder': 'e.g. James Clear (optional)',
            }),
            'file': forms.FileInput(attrs={
                'class': 'hidden',
                'accept': '.pdf',
                'id': 'pdf-file-input',
            }),
        }

    def clean_file(self):
        f = self.cleaned_data.get('file')
        if f:
            if not f.name.lower().endswith('.pdf'):
                raise forms.ValidationError('Only PDF files are supported.')
            if f.size > 52428800:
                raise forms.ValidationError('File size must be under 50 MB.')
        return f


class ReadingSettingsForm(forms.ModelForm):
    class Meta:
        model = ReadingSettings
        fields = [
            'reading_mode', 'daily_pages', 'daily_minutes',
            'reading_speed', 'words_per_page', 'preferred_time',
        ]
        widgets = {
            'reading_mode': forms.RadioSelect(attrs={'class': 'mode-radio'}),
            'daily_pages': forms.NumberInput(attrs={
                'class': 'form-input', 'min': 1, 'max': 500, 'placeholder': '20'
            }),
            'daily_minutes': forms.NumberInput(attrs={
                'class': 'form-input', 'min': 5, 'max': 480, 'placeholder': '30'
            }),
            'reading_speed': forms.NumberInput(attrs={
                'class': 'form-input', 'min': 50, 'max': 1000, 'placeholder': '250'
            }),
            'words_per_page': forms.NumberInput(attrs={
                'class': 'form-input', 'min': 100, 'max': 500, 'placeholder': '250'
            }),
            'preferred_time': forms.TimeInput(attrs={
                'class': 'form-input', 'type': 'time'
            }),
        }
