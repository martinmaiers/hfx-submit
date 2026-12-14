from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views

v1_patterns = [
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="v1:schema"), name="docs"),
    path("me", views.MeView.as_view(), name="me"),
]

# A breaking change adds a sibling /api/v2/.
urlpatterns = [
    path("api/v1/", include((v1_patterns, "v1"), namespace="v1")),
]
