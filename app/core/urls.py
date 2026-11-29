from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

urlpatterns = [
    path("", views.home, name="home"),
    path("sign-in/", views.SignIn.as_view(), name="login"),
    path("sign-out/", LogoutView.as_view(), name="logout"),
    path("my-day/", views.my_day, name="my_day_today"),
    path("my-day/<str:day>/", views.my_day, name="my_day"),
    path("my-day/<str:day>/entries/", views.entry_add, name="entry_add"),
    path("my-day/<str:day>/note/", views.daynote_add, name="daynote_add"),
    path("my-day/<str:day>/office-time/", views.attendance_set, name="attendance_set"),
    path("entries/<int:pk>/", views.entry_row, name="entry_row"),
    path("entries/<int:pk>/edit/", views.entry_edit, name="entry_edit"),
    path("entries/<int:pk>/save/", views.entry_update, name="entry_update"),
    path("entries/<int:pk>/delete/", views.entry_delete, name="entry_delete"),
    path("entries/<int:pk>/restore/", views.entry_restore, name="entry_restore"),
    path("entries/<int:pk>/comments/", views.comment_add, name="comment_add"),
    path("entries/<int:pk>/seen/", views.comments_seen, name="comments_seen"),
    path("my-tasks/", views.soon, {"nav": "my-tasks"}),
    path("attendance/", views.soon, {"nav": "attendance"}),
    path("updates/", views.soon, {"nav": "updates"}),
    path("profile/", views.soon, {"nav": "profile"}),
    path("feed/", views.feed, name="feed"),
    path("feed/read/", views.feed_read, name="feed_read"),
]
