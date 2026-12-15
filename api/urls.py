from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from . import views

v1_patterns = [
    path("schema", SpectacularAPIView.as_view(), name="schema"),
    path("docs", SpectacularSwaggerView.as_view(url_name="v1:schema"), name="docs"),
    path("me", views.MeView.as_view(), name="me"),
    path("submissions", views.SubmissionListCreate.as_view(), name="submissions"),
    path("submissions/<int:pk>", views.SubmissionDetail.as_view(), name="submission"),
    path("submissions/<int:pk>/submit", views.SubmissionSubmit.as_view(), name="submission-submit"),
    path(
        "submissions/<int:pk>/validation",
        views.SubmissionValidation.as_view(),
        name="submission-validation",
    ),
    path("submissions/<int:pk>/events", views.SubmissionEvents.as_view(), name="submission-events"),
    path("tokens", views.TokenListCreate.as_view(), name="tokens"),
    path("tokens/<int:pk>/revoke", views.TokenRevoke.as_view(), name="token-revoke"),
]

# A breaking change adds a sibling /api/v2/.
urlpatterns = [
    path("api/v1/", include((v1_patterns, "v1"), namespace="v1")),
]
