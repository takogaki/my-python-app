from django.urls import path

from . import views

app_name = "random_call"
urlpatterns = [
    path("", views.random_call, name="index"),
    path("preferences/reset/", views.reset_preferences, name="reset_preferences"),
    path("test/", views.random_call_test, name="test"),
    path("<uuid:call_id>/turn/", views.turn_credentials, name="turn"),
    path("<uuid:call_id>/safety/", views.safety_action, name="safety"),
    path("<uuid:call_id>/summary/", views.call_summary, name="summary"),
]
