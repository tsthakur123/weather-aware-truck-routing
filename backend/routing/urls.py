from django.urls import path

from .views import HealthView, RouteAnalyzeView

urlpatterns = [
    path("api/v1/health/", HealthView.as_view(), name="api-health"),
    path("api/v1/routes/analyze/", RouteAnalyzeView.as_view(), name="api-routes-analyze"),
]
