from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("login/", views.login_page, name="login"),
    path("auth/orcid/login/", views.orcid_login, name="orcid-login"),
    path("auth/orcid/callback/", views.orcid_callback, name="orcid-callback"),
    path("onboarding/", views.onboarding, name="onboarding"),
    path("logout/", views.logout_view, name="logout"),
]
