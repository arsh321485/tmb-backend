from django.urls import path

from . import views

urlpatterns = [
    path("api/threats", views.threats),
    path("api/stats", views.stats),
    path("api/sources", views.sources),
    path("api/health", views.health),
    path("api/geo", views.geo),
    path("api/regulators", views.regulators_list),
    path("api/regulators/<str:code>", views.regulators_detail),
    path("api/refresh", views.refresh),
]
