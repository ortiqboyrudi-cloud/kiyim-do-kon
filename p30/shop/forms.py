from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError


class EmailRegistrationForm(forms.Form):
    username = forms.CharField(label='Ism', max_length=150)
    password = forms.CharField(label='Parol', widget=forms.PasswordInput)
    password_confirm = forms.CharField(label='Parolni takrorlang', widget=forms.PasswordInput)

    def clean_username(self):
        username = self.cleaned_data['username'].strip()
        user_model = get_user_model()
        if user_model.objects.filter(username__iexact=username).exists():
            raise ValidationError('Bu ism bilan profil mavjud.')
        return username

    def clean(self):
        cleaned = super().clean()
        password = cleaned.get('password')
        password_confirm = cleaned.get('password_confirm')
        if password and password_confirm and password != password_confirm:
            self.add_error('password_confirm', 'Parollar mos kelmadi.')
        if password:
            user_model = get_user_model()
            try:
                validate_password(password, user_model(username=cleaned.get('username', '')))
            except ValidationError as error:
                self.add_error('password', error)
        return cleaned


class EmailLoginForm(forms.Form):
    username = forms.CharField(label='Ism')
    password = forms.CharField(label='Parol', widget=forms.PasswordInput)


class EmailCodeForm(forms.Form):
    code = forms.RegexField(
        regex=r'^\d{6}$',
        label='Emailga kelgan 6 xonali kod',
        error_messages={'invalid': '6 xonali kodni kiriting.'},
    )


class CustomerProfileForm(forms.Form):
    first_name = forms.CharField(label='Ism', max_length=150, required=False)
    email = forms.EmailField(
        label='Email',
        required=False,
        disabled=True,
        help_text='Kirish emailingiz tasdiqlash uchun o‘zgartirilmaydi.',
    )
    phone = forms.CharField(label='Telefon', max_length=30, required=False)
    address = forms.CharField(label='Manzil', required=False, widget=forms.Textarea(attrs={'rows': 3}))
