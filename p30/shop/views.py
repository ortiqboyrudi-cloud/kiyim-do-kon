import json
import logging
import secrets
import smtplib
import time
from datetime import timedelta
from decimal import Decimal
from urllib.error import URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.decorators import login_required, user_passes_test
from django.db import transaction
from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from .forms import CustomerProfileForm, EmailCodeForm, EmailLoginForm, EmailRegistrationForm
from .models import Category, Product, Order, OrderItem, CustomerProfile, EmailCode

logger = logging.getLogger(__name__)


def store(request):
    profile = None
    if request.user.is_authenticated:
        profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    return render(request, 'store.html', {'customer_profile': profile})


def hanger(request):
    return redirect('/#hanger')


def register(request):
    if request.user.is_authenticated:
        return redirect('profile')
    form = EmailRegistrationForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        username = form.cleaned_data['username']
        with transaction.atomic():
            user = get_user_model().objects.create_user(
                username=username,
                first_name=username,
                password=form.cleaned_data['password'],
            )
            CustomerProfile.objects.create(
                user=user,
            )
        login(request, user, backend='django.contrib.auth.backends.ModelBackend')
        return redirect('profile')
    return render(request, 'account/register.html', {'form': form})


def _send_email_code(request, email, purpose):
    now = timezone.now()
    code_record, created = EmailCode.objects.get_or_create(
        email=email,
        purpose=purpose,
        defaults={
            'code_hash': '',
            'sent_at': now,
            'expires_at': now,
        },
    )
    if not created and now - code_record.sent_at < timedelta(seconds=60):
        messages.error(request, 'Yangi kod so‘rashdan oldin bir daqiqa kuting.')
        return False

    code = f'{secrets.randbelow(1_000_000):06d}'
    code_record.code_hash = make_password(code)
    code_record.sent_at = now
    code_record.expires_at = now + timedelta(minutes=10)
    code_record.attempts = 0
    code_record.save(update_fields=['code_hash', 'sent_at', 'expires_at', 'attempts'])

    purpose_text = 'profilni tasdiqlash' if purpose == 'signup' else 'profilga kirish'
    try:
        sent = send_mail(
            'P-30 tasdiqlash kodi',
            f'P-30 {purpose_text} kodi: {code}\nKod 10 daqiqa amal qiladi.',
            settings.DEFAULT_FROM_EMAIL,
            [email],
            fail_silently=False,
        )
    except (OSError, smtplib.SMTPException):
        logger.exception('P-30 tasdiqlash kodini emailga yuborib bo‘lmadi')
        code_record.delete()
        messages.error(request, 'Emailga kod yuborilmadi. Gmail SMTP sozlamalarini tekshiring.')
        return False
    if sent != 1:
        code_record.delete()
        messages.error(request, 'Emailga kod yuborilmadi. Email sozlamalarini tekshiring.')
        return False
    return True


def email_login(request):
    if request.user.is_authenticated:
        return redirect('profile')
    form = EmailLoginForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        user = authenticate(
            request,
            username=form.cleaned_data['username'].strip(),
            password=form.cleaned_data['password'],
        )
        if user is None:
            form.add_error(None, 'Ism yoki parol noto‘g‘ri.')
        else:
            login(request, user)
            return redirect('profile')
    return render(request, 'account/login.html', {'form': form})


def verify_email_code(request):
    email = request.session.get('pending_email')
    purpose = request.session.get('pending_code_purpose')
    if not email or purpose not in ('signup', 'login'):
        return redirect('account_login')

    form = EmailCodeForm(request.POST or None)
    if request.method == 'POST' and form.is_valid():
        code_record = EmailCode.objects.filter(email=email, purpose=purpose).first()
        if code_record is None or code_record.expires_at <= timezone.now():
            if code_record:
                code_record.delete()
            form.add_error('code', 'Kod eskirgan. Yangi kod so‘rang.')
        elif code_record.attempts >= 5:
            form.add_error('code', 'Urinishlar tugadi. Yangi kod so‘rang.')
        elif not check_password(form.cleaned_data['code'], code_record.code_hash):
            code_record.attempts += 1
            code_record.save(update_fields=['attempts'])
            form.add_error('code', 'Kod noto‘g‘ri.')
        else:
            user = get_user_model().objects.filter(email__iexact=email).first()
            if user is None:
                code_record.delete()
                request.session.pop('pending_email', None)
                request.session.pop('pending_code_purpose', None)
                return redirect('account_login')
            if purpose == 'signup' and not user.is_active:
                user.is_active = True
                user.save(update_fields=['is_active'])
            code_record.delete()
            request.session.pop('pending_email', None)
            request.session.pop('pending_code_purpose', None)
            CustomerProfile.objects.get_or_create(user=user)
            login(request, user, backend='django.contrib.auth.backends.ModelBackend')
            return redirect('profile')
    return render(request, 'account/verify.html', {'form': form, 'email': email})


@require_POST
def resend_email_code(request):
    email = request.session.get('pending_email')
    purpose = request.session.get('pending_code_purpose')
    if not email or purpose not in ('signup', 'login'):
        return redirect('account_login')
    if _send_email_code(request, email, purpose):
        messages.success(request, 'Yangi kod emailingizga yuborildi.')
    return redirect('account_verify')


def google_login(request):
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        messages.error(request, 'Google orqali kirish hali sozlanmagan.')
        return redirect('account_login')
    state = secrets.token_urlsafe(32)
    request.session['google_oauth_state'] = state
    callback = request.build_absolute_uri(reverse('google_callback'))
    params = urlencode({
        'client_id': settings.GOOGLE_CLIENT_ID,
        'redirect_uri': callback,
        'response_type': 'code',
        'scope': 'openid email profile',
        'state': state,
        'prompt': 'select_account',
    })
    return redirect(f'https://accounts.google.com/o/oauth2/v2/auth?{params}')


def google_callback(request):
    expected_state = request.session.pop('google_oauth_state', None)
    if not expected_state or request.GET.get('state') != expected_state:
        messages.error(request, 'Google kirish tasdiqlanmadi. Qaytadan urinib ko‘ring.')
        return redirect('account_login')
    if request.GET.get('error') or not request.GET.get('code'):
        messages.error(request, 'Google orqali kirish bekor qilindi yoki yakunlanmadi.')
        return redirect('account_login')
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        messages.error(request, 'Google orqali kirish hali sozlanmagan.')
        return redirect('account_login')

    callback = request.build_absolute_uri(reverse('google_callback'))
    token_request = Request(
        'https://oauth2.googleapis.com/token',
        data=urlencode({
            'code': request.GET['code'],
            'client_id': settings.GOOGLE_CLIENT_ID,
            'client_secret': settings.GOOGLE_CLIENT_SECRET,
            'redirect_uri': callback,
            'grant_type': 'authorization_code',
        }).encode(),
        headers={'Accept': 'application/json'},
        method='POST',
    )
    try:
        with urlopen(token_request, timeout=10) as response:
            tokens = json.loads(response.read())
        if not isinstance(tokens, dict):
            raise ValueError('Google token response was not an object')
        id_token = tokens.get('id_token')
        if not isinstance(id_token, str):
            raise ValueError('Google token response did not contain an ID token')
        token_info_url = 'https://oauth2.googleapis.com/tokeninfo?' + urlencode({'id_token': id_token})
        with urlopen(token_info_url, timeout=10) as response:
            claims = json.loads(response.read())
        if not isinstance(claims, dict):
            raise ValueError('Google token claims were not an object')
    except (OSError, URLError, TimeoutError, ValueError):
        logger.exception('Google OAuth tekshiruvi muvaffaqiyatsiz tugadi')
        messages.error(request, 'Google orqali kirib bo‘lmadi. Sozlamalarni tekshiring.')
        return redirect('account_login')

    try:
        token_expiry = int(claims.get('exp', 0))
    except (TypeError, ValueError):
        token_expiry = 0
    verified = claims.get('email_verified') in (True, 'true')
    valid_issuer = claims.get('iss') in ('accounts.google.com', 'https://accounts.google.com')
    if (
        claims.get('aud') != settings.GOOGLE_CLIENT_ID
        or not valid_issuer
        or not verified
        or token_expiry <= int(time.time())
        or not isinstance(claims.get('email'), str)
    ):
        messages.error(request, 'Google akkauntini tasdiqlab bo‘lmadi.')
        return redirect('account_login')

    email = claims['email'].strip().lower()
    if not email:
        messages.error(request, 'Google akkauntini tasdiqlab bo‘lmadi.')
        return redirect('account_login')
    user_model = get_user_model()
    user = user_model.objects.filter(email__iexact=email).first()
    if user is None:
        user = user_model.objects.create_user(
            username=f'google_{secrets.token_hex(16)}',
            email=email,
            first_name=claims.get('name', '')[:150] if isinstance(claims.get('name', ''), str) else '',
        )
    elif not user.is_active:
        user.is_active = True
        user.save(update_fields=['is_active'])
    CustomerProfile.objects.get_or_create(user=user)
    login(request, user, backend='django.contrib.auth.backends.ModelBackend')
    return redirect('profile')


@login_required(login_url='account_login')
def profile(request):
    customer_profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
    if request.method == 'POST':
        form = CustomerProfileForm(request.POST, initial={'email': request.user.email})
        if form.is_valid():
            request.user.first_name = form.cleaned_data['first_name'].strip()
            request.user.save(update_fields=['first_name'])
            customer_profile.phone = form.cleaned_data['phone'].strip()
            customer_profile.address = form.cleaned_data['address'].strip()
            customer_profile.save(update_fields=['phone', 'address', 'updated_at'])
            messages.success(request, 'Profil ma’lumotlari saqlandi')
            return redirect('profile')
    else:
        form = CustomerProfileForm(initial={
            'first_name': request.user.first_name,
            'email': request.user.email,
            'phone': customer_profile.phone,
            'address': customer_profile.address,
        })
    orders = Order.objects.filter(user=request.user).prefetch_related('items__product')
    return render(request, 'account/profile.html', {
        'form': form,
        'orders': orders,
        'customer_profile': customer_profile,
    })


def products_api(request):
    products = Product.objects.filter(is_active=True).select_related('category')
    data = [{
        'id': p.id,
        'name': p.name,
        'slug': p.slug,
        'category': p.category.name,
        'price': str(p.price),
        'front_image': p.front_image.url,
        'back_image': p.back_image.url if p.back_image else '',
        'sizes': [s.strip() for s in p.sizes.split(',') if s.strip()],
    } for p in products]
    return JsonResponse({'products': data})


@require_POST
def cart_add(request):
    data = json.loads(request.body or '{}')
    product = get_object_or_404(Product, pk=data.get('product_id'), is_active=True)
    size = str(data.get('size', '')).strip()
    if size not in [s.strip() for s in product.sizes.split(',')]:
        return JsonResponse({'error': 'Noto‘g‘ri razmer'}, status=400)
    quantity = max(1, min(int(data.get('quantity', 1)), 99))
    cart = request.session.setdefault('cart', [])
    key = next((i for i, item in enumerate(cart) if item['product_id'] == product.id and item['size'] == size), None)
    if key is None:
        cart.append({'product_id': product.id, 'size': size, 'quantity': quantity})
    else:
        cart[key]['quantity'] = min(cart[key]['quantity'] + quantity, 99)
    request.session.modified = True
    return JsonResponse({'cart': cart_get_data(request)})


def cart_get_data(request):
    items = []
    total = Decimal('0')
    for item in request.session.get('cart', []):
        product = Product.objects.filter(pk=item['product_id'], is_active=True).first()
        if not product:
            continue
        line_total = product.price * item['quantity']
        total += line_total
        items.append({
            'product_id': product.id,
            'name': product.name,
            'size': item['size'],
            'quantity': item['quantity'],
            'price': str(product.price),
            'line_total': str(line_total),
            'image': product.front_image.url,
        })
    return {'items': items, 'total': str(total)}


def cart_get(request):
    return JsonResponse(cart_get_data(request))


@require_POST
def cart_set(request):
    data = json.loads(request.body or '{}')
    product = get_object_or_404(Product, pk=data.get('product_id'), is_active=True)
    size = str(data.get('size', '')).strip()
    quantity = max(0, min(int(data.get('quantity', 1)), 99))
    cart = request.session.setdefault('cart', [])
    cart = [item for item in cart if not (item['product_id'] == product.id and item['size'] == size)]
    if quantity:
        cart.append({'product_id': product.id, 'size': size, 'quantity': quantity})
    request.session['cart'] = cart
    request.session.modified = True
    return JsonResponse(cart_get_data(request))


@require_POST
def cart_remove(request):
    data = json.loads(request.body or '{}')
    product_id = data.get('product_id')
    size = str(data.get('size', '')).strip()
    cart = request.session.setdefault('cart', [])
    cart = [
        item for item in cart
        if not (item['product_id'] == product_id and item['size'] == size)
    ]
    request.session['cart'] = cart
    request.session.modified = True
    return JsonResponse(cart_get_data(request))


@require_POST
@transaction.atomic
def checkout(request):
    data = json.loads(request.body or '{}')
    name = str(data.get('name', '')).strip()
    phone = str(data.get('phone', '')).strip()
    address = str(data.get('address', '')).strip()
    cart = cart_get_data(request)
    if not name or not phone or not address:
        return JsonResponse({'error': 'Ism, telefon va manzil talab qilinadi'}, status=400)
    if not cart['items']:
        return JsonResponse({'error': 'Savat bo‘sh'}, status=400)
    order = Order.objects.create(
        user=request.user if request.user.is_authenticated else None,
        customer_name=name,
        phone=phone,
        address=address,
        note=str(data.get('note', '')).strip(),
        total=Decimal(cart['total']),
    )
    for item in cart['items']:
        product = Product.objects.get(pk=item['product_id'])
        OrderItem.objects.create(
            order=order,
            product=product,
            size=item['size'],
            quantity=item['quantity'],
            price=Decimal(item['price']),
        )
    if request.user.is_authenticated:
        profile, _ = CustomerProfile.objects.get_or_create(user=request.user)
        profile.phone = phone
        profile.address = address
        profile.save(update_fields=['phone', 'address', 'updated_at'])
        if request.user.first_name != name:
            request.user.first_name = name
            request.user.save(update_fields=['first_name'])
    request.session['cart'] = []
    request.session.modified = True
    return JsonResponse({'success': True, 'order_id': order.id})


def dashboard_login(request):
    if request.user.is_authenticated and request.user.is_staff:
        return redirect('dashboard')
    if request.method == 'POST':
        user = authenticate(request, username=request.POST.get('username'), password=request.POST.get('password'))
        if user is not None and user.is_staff:
            login(request, user)
            return redirect(request.GET.get('next') or 'dashboard')
        messages.error(request, 'Login yoki parol noto‘g‘ri')
    return render(request, 'dashboard/login.html')


staff_required = user_passes_test(lambda u: u.is_active and u.is_staff, login_url='dashboard_login')


@staff_required
def dashboard(request):
    context = {
        'product_count': Product.objects.count(),
        'order_count': Order.objects.count(),
        'new_order_count': Order.objects.filter(status='new').count(),
    }
    return render(request, 'dashboard/index.html', context)


@staff_required
def dashboard_products(request):
    if request.method == 'POST':
        category, _ = Category.objects.get_or_create(name=request.POST.get('category', 'Umumiy'), defaults={'slug': 'umumiy'})
        product = Product(
            category=category,
            name=request.POST['name'],
            slug=request.POST['slug'],
            price=request.POST['price'],
            sizes=request.POST.get('sizes', 'S,M,L,XL'),
            description=request.POST.get('description', ''),
            is_active=request.POST.get('is_active') == 'on',
        )
        product.front_image = request.FILES['front_image']
        if request.FILES.get('back_image'):
            product.back_image = request.FILES['back_image']
        product.save()
        messages.success(request, 'Mahsulot qo‘shildi')
        return redirect('dashboard_products')
    return render(request, 'dashboard/products.html', {'products': Product.objects.select_related('category')})


@staff_required
def dashboard_orders(request):
    if request.method == 'POST':
        order = get_object_or_404(Order, pk=request.POST['order_id'])
        order.status = request.POST['status']
        order.save(update_fields=['status'])
        messages.success(request, 'Buyurtma holati yangilandi')
    return render(request, 'dashboard/orders.html', {'orders': Order.objects.prefetch_related('items')})
