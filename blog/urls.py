from django.urls import path
from . import views

app_name = "blog"
urlpatterns = [
    path("", views.frontpage, name="frontpage"),
    path("posts/create/", views.post_create, name="post_create"),
    path('posts/<slug:slug>/', views.post_detail, name="post_detail"),
    path("posts/<slug:slug>/end-live/", views.end_live, name="end_live"),
    path("post/<slug:slug>/delete/", views.delete_post, name="delete_post"),
    path("comment/<int:pk>/delete/", views.delete_comment, name="delete_comment"),
    path("posts/<int:post_id>/save/", views.save_post, name="save_post"),
    path("posts/<int:post_id>/toggle-save/", views.toggle_save_post, name="toggle_save_post"),
    path("report/<int:post_id>/", views.report_post, name="report_post"),
    path("comment/report/<int:comment_id>/", views.report_comment, name="report_comment"),
    
    # like機能のURLパターン
    path("like/<int:post_id>/", views.toggle_post_like, name="toggle_post_like"),
    path("comment/<int:comment_id>/like/", views.toggle_comment_like, name="toggle_comment_like"),
]