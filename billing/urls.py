from django.urls import path

from . import views, webhooks

urlpatterns = [
    path("api/billing/checkout", views.create_checkout_session),
    path("api/billing/config", views.publishable_key),
    path("api/billing/slack-checkout", views.slack_checkout_redirect),
    path("api/billing/webhook", webhooks.stripe_webhook),
]
