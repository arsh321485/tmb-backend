from django.urls import path

from . import views

urlpatterns = [
    path("slack/", views.slack_login, name="slack_login"),
    path("slack/callback/", views.slack_callback, name="slack_callback"),
    path("me/", views.me, name="me"),
    path("org-profile/pending/", views.save_pending_org_profile, name="save_pending_org_profile"),
]
