from django.urls import path

from .views import demo_login_view

urlpatterns = [
    path("", demo_login_view, name="demo"),
]
