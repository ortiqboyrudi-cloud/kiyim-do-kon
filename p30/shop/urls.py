from django.urls import path
from django.contrib.auth import views as auth_views
from . import views

urlpatterns = [
    path('', views.store, name='store'),
    path('shop/', views.store, name='shop'),
    path('hanger/', views.hanger, name='hanger'),
    path('profile/', views.profile, name='profile'),
    path('account/register/', views.register, name='account_register'),
    path('account/login/', views.email_login, name='account_login'),
    path('account/logout/', auth_views.LogoutView.as_view(next_page='store'), name='account_logout'),
    path('account/verify/', views.verify_email_code, name='account_verify'),
    path('account/resend-code/', views.resend_email_code, name='account_resend_code'),
    path('account/google/', views.google_login, name='google_login'),
    path('account/google/callback/', views.google_callback, name='google_callback'),
    path('api/products/', views.products_api, name='products_api'),
    path('api/cart/add/', views.cart_add, name='cart_add'),
    path('api/cart/', views.cart_get, name='cart_get'),
    path('api/cart/set/', views.cart_set, name='cart_set'),
    path('api/cart/remove/', views.cart_remove, name='cart_remove'),
    path('api/checkout/', views.checkout, name='checkout'),
    path('dashboard/login/', views.dashboard_login, name='dashboard_login'),
    path('dashboard/logout/', auth_views.LogoutView.as_view(next_page='dashboard_login'), name='dashboard_logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('dashboard/products/', views.dashboard_products, name='dashboard_products'),
    path('dashboard/orders/', views.dashboard_orders, name='dashboard_orders'),
]
