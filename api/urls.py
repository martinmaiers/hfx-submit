from django.urls import include, path

from . import views

v1_patterns = [
    path("me", views.MeView.as_view(), name="me"),
]

# A breaking change adds a sibling /api/v2/.
urlpatterns = [
    path("api/v1/", include((v1_patterns, "v1"), namespace="v1")),
]
