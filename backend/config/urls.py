from django.urls import path

from routing import views

urlpatterns = [
    path("api/health", views.health),
    path("api/trips", views.create_trip),
    path("api/trips/<str:trip_id>/assess", views.assess),
]
