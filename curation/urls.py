from django.urls import path

from . import views

app_name = "curation"
urlpatterns = [
    path("curation/", views.queue, name="queue"),
    path("curation/<int:pk>/", views.detail, name="detail"),
    path("curation/<int:pk>/approve/", views.approve, name="approve"),
    path("curation/<int:pk>/request-fixes/", views.request_fixes, name="request-fixes"),
    path("curation/<int:pk>/reject/", views.reject, name="reject"),
    path("curation/<int:pk>/retry/", views.retry, name="retry"),
]
