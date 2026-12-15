from django.urls import include, path

urlpatterns = [
    path("", include("core.urls")),
    path("", include("accounts.urls")),
    path("", include("api.urls")),
]
urlpatterns += [path("", include("web.urls"))]
urlpatterns += [path("", include("curation.urls"))]
