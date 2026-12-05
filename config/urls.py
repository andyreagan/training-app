from django.apps import apps
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path("admin/", admin.site.urls),
    path("demo/", include("apps.demo.urls")),
    path("accounts/", include("apps.accounts.urls")),
    path("plans/", include("apps.plans.urls")),
    path("scheduler/", include("apps.scheduler.urls")),
    path("devices/", include("apps.devices.urls")),
    path("integrations/", include("apps.integrations.urls")),
    path("fatigue/", include("apps.fatigue.urls")),
    path("", include("apps.pages.urls")),  # /, /about/, /dashboard/
]

# Include mock Strava API routes when the mock app is installed (testing only)
if apps.is_installed("apps.mock_strava"):
    urlpatterns += [
        path("mock-strava/", include("apps.mock_strava.urls")),
    ]
