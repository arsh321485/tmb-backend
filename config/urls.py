"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""

from django.contrib import admin
from django.http import JsonResponse
from django.urls import include, path

from cards.views import serve_static_asset


def version(request):
    """Plain-text check for whether a Render deploy actually picked up the
    latest pushed commit -- reads it live from git rather than baking it in
    at build time, so it always reflects what's really running right now."""
    import subprocess

    try:
        commit = subprocess.check_output(["git", "rev-parse", "--short", "HEAD"], timeout=5).decode().strip()
    except Exception:
        commit = "unknown"
    return JsonResponse({"commit": commit})


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/version/", version, name="version"),
    path("api/auth/", include("accounts.urls")),
    path("api/commands/", include("commands.urls")),
    path("api/events/", include("home_tab.urls")),
    path("api/interactivity/", include("cards.urls")),
    path("api/teams-portal/", include("teams_portal.urls")),
    path("api/scenario-portal/", include("scenario_portal.urls")),
    path("api/chatbot/", include("chatbot.urls")),
    # Website backend (live threats + country/regulators) -- sir's call:
    # one Render service for everything instead of a second deployment,
    # reached under its own sub-paths rather than a separate URL.
    path("", include("livethreats.urls")),
    # Stripe checkout for the pricing page (same one-backend pattern).
    path("", include("billing.urls")),
    # Partners page application form (was a pure UI mockup before -- see
    # partners app docstring).
    path("", include("partners.urls")),
    # Real public URLs for images referenced from Slack cards (e.g. the
    # Welcome banner, and the per-role card images rendered on the fly
    # under static_assets/generated/) -- Slack fetches these itself, so
    # they need to be reachable over plain HTTPS, not a local file path.
    # <path:> (not <str:>) so a "generated/<file>.png" subpath matches too.
    path("assets/<path:filename>", serve_static_asset, name="static_asset"),
]
