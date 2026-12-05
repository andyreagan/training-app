from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("about/", views.about, name="about"),
    path("about/calculations/", views.calculations, name="calculations"),
    path("about/calculations/<slug:slug>/", views.calculation, name="calculation"),
    path("dashboard/", views.dashboard_view, name="dashboard"),
]
