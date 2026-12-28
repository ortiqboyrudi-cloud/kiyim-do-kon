import re
from tempfile import TemporaryDirectory
from datetime import timedelta

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core import mail
from django.contrib.auth.hashers import make_password
from django.test import TestCase, override_settings
from django.contrib.auth import get_user_model
from django.utils import timezone

from .models import Category, CustomerProfile, EmailCode, Order, Product


@override_settings(EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend')
class CustomerAccountTests(TestCase):
    def setUp(self):
        self.media_dir = TemporaryDirectory()
        self.addCleanup(self.media_dir.cleanup)
        media_settings = override_settings(MEDIA_ROOT=self.media_dir.name)
        media_settings.enable()
        self.addCleanup(media_settings.disable)

        self.category = Category.objects.create(name='Kiyimlar', slug='kiyimlar')
        self.product = Product.objects.create(
            category=self.category,
            name='Sinov xudi',
            slug='sinov-xudi',
            price='30.00',
            sizes='S,M,L,XL',
            front_image=SimpleUploadedFile('front.webp', b'test image', content_type='image/webp'),
        )

    def test_registration_logs_in_with_name_and_password(self):
        response = self.client.post('/account/register/', {
            'username': 'Ali',
            'password': 'Safe-P30-Password-928!',
            'password_confirm': 'Safe-P30-Password-928!',
        })

        self.assertRedirects(response, '/profile/')
        user = get_user_model().objects.get(username='Ali')
        self.assertTrue(user.is_active)
        self.assertTrue(CustomerProfile.objects.filter(user=user).exists())
        self.assertEqual(self.client.get('/profile/').status_code, 200)

    def test_login_accepts_name_and_password(self):
        user = get_user_model().objects.create_user(
            username='Ali',
            password='Safe-P30-Password-928!',
        )
        response = self.client.post('/account/login/', {
            'username': user.username,
            'password': 'Safe-P30-Password-928!',
        })
        self.assertRedirects(response, '/profile/')
        self.assertEqual(self.client.get('/profile/').status_code, 200)

    def test_profile_logout_is_explicit_and_store_link_is_separate(self):
        user = get_user_model().objects.create_user(
            username='Ali',
            password='Safe-P30-Password-928!',
        )
        self.client.force_login(user)

        profile = self.client.get('/profile/')
        self.assertContains(profile, 'Chiqish')
        self.assertContains(profile, 'href="/#hanger"')

        logout_response = self.client.post('/account/logout/')
        self.assertRedirects(logout_response, '/')
        self.assertRedirects(self.client.get('/profile/'), '/account/login/?next=/profile/')

    def test_profile_store_link_opens_hanger_once_and_home_refresh_keeps_zipper(self):
        home = self.client.get('/')
        self.assertContains(home, '<canvas id="zip"')
        zipper_canvas = home.content.index(b'<canvas id="zip"')
        direct_hanger_branch = home.content.index(b"if(location.hash==='#hanger'){")
        self.assertGreater(direct_hanger_branch, zipper_canvas)

        old_shop_url = self.client.get('/shop/')
        self.assertContains(old_shop_url, '<canvas id="zip"')

        hanger_route = self.client.get('/hanger/')
        self.assertRedirects(hanger_route, '/#hanger', fetch_redirect_response=False)

    @override_settings(GOOGLE_CLIENT_ID='test-client-id', GOOGLE_CLIENT_SECRET='test-client-secret')
    def test_google_login_fails_closed_without_valid_oauth_state(self):
        response = self.client.get('/account/google/callback/?code=not-a-real-code&state=invalid')
        self.assertRedirects(response, '/account/login/')

    @override_settings(GOOGLE_CLIENT_ID='', GOOGLE_CLIENT_SECRET='')
    def test_google_login_reports_missing_credentials(self):
        response = self.client.get('/account/google/')
        self.assertRedirects(response, '/account/login/')
        self.assertContains(self.client.get('/account/login/'), 'Ism va parolingizni kiriting.')

    def test_authenticated_checkout_appears_in_profile_with_selected_size(self):
        user = get_user_model().objects.create_user(username='buyer', password='Safe-P30-Password-928!')
        self.client.force_login(user)
        add_response = self.client.post('/api/cart/add/', {
            'product_id': self.product.id,
            'size': 'XL',
            'quantity': 1,
        }, content_type='application/json')
        order_response = self.client.post('/api/checkout/', {
            'name': 'Ali',
            'phone': '998901234567',
            'address': 'Toshkent',
        }, content_type='application/json')

        self.assertEqual(add_response.status_code, 200)
        self.assertEqual(order_response.status_code, 200)
        order = Order.objects.get(pk=order_response.json()['order_id'])
        self.assertEqual(order.user, user)
        self.assertEqual(order.items.get().size, 'XL')
        self.assertContains(self.client.get('/profile/'), 'Sinov xudi')
