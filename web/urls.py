from django.urls import path

from . import views

urlpatterns = [
    path("submit/new/", views.start, name="wizard-start"),
    path("submit/<int:pk>/", views.resume, name="wizard-resume"),
    path("submit/<int:pk>/done/", views.done, name="wizard-done"),
    path("submit/<int:pk>/<slug:slug>/", views.wizard_step, name="wizard"),
]
