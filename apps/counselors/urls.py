from django.urls import path, include
from rest_framework.routers import DefaultRouter
from .views import CounselorViewSet, CounselorProfileManageView
from .applications import CounselorApplyView
from .photos import CounselorPhotoView, MyPhotoView
from .dashboard import (
    CounselorOverviewView, CounselorStudentsView, AvailabilityView,
    AvailabilityDetailView, BookableTimesView,
)

app_name = 'counselors'

router = DefaultRouter()
router.register('', CounselorViewSet, basename='counselor')

urlpatterns = [
    path('apply/', CounselorApplyView.as_view(), name='apply'),
    path('me/', CounselorProfileManageView.as_view(), name='counselor_me'),
    path('me/photo/', MyPhotoView.as_view(), name='my_photo'),
    path('<uuid:counselor_id>/photo/', CounselorPhotoView.as_view(), name='photo'),
    path('dashboard/', CounselorOverviewView.as_view(), name='dashboard'),
    path('students/', CounselorStudentsView.as_view(), name='students'),
    path('me/availability/', AvailabilityView.as_view(), name='availability'),
    path('me/availability/<int:slot_id>/', AvailabilityDetailView.as_view(), name='availability_detail'),
    path('<uuid:counselor_id>/times/', BookableTimesView.as_view(), name='times'),
    path('', include(router.urls)),
]
