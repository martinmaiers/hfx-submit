from django.urls import path

from . import authorize, views

urlpatterns = [
    path("submit/new/", views.start, name="wizard-start"),
    path("submit/<int:pk>/", views.resume, name="wizard-resume"),
    path("submit/<int:pk>/done/", views.done, name="wizard-done"),
    # Must precede the wizard slug route, which would match "authorize".
    path("submit/<int:pk>/authorize/", authorize.authorize, name="authorize"),
    path("submit/<int:pk>/<slug:slug>/", views.wizard_step, name="wizard"),
]
