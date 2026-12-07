from django.urls import path

from . import views

urlpatterns = [
    path("api/billing/checkout", views.create_checkout_session),
    path("api/billing/config", views.publishable_key),
]
