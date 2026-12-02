from django.urls import path

from . import views

urlpatterns = [
    path("install/", views.chatbot_install, name="chatbot_install"),
    path("install/callback/", views.chatbot_callback, name="chatbot_callback"),
    path("events/", views.chatbot_events, name="chatbot_events"),
    path("interactivity/", views.chatbot_interactivity, name="chatbot_interactivity"),
]
