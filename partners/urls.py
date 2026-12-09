from django.urls import path

from . import views

urlpatterns = [
    path("api/partners/apply", views.apply),
    path("api/partners/applications", views.applications),
]
