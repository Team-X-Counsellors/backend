"""
Counsellor profile photos.

Stored in the database (the host's disk is wiped on every deploy) and always re-encoded: that
shrinks them, drops EXIF data such as GPS position, and means we never serve the uploaded bytes.
"""
import io

from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from PIL import Image, ImageOps, UnidentifiedImageError
from rest_framework import status
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import MultiPartParser
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from api.permissions import IsCounselor
from .models import CounselorProfile

MAX_PHOTO_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 40_000_000  # refuse small files that expand into enormous images
SIDE = 400


def photo_path(profile):
    """Path the app loads the photo from, or None. The version changes when the photo does."""
    if not profile.photo_updated_at:
        return None
    return f'/api/counselors/{profile.id}/photo/?v={int(profile.photo_updated_at.timestamp())}'


def square_jpeg(upload):
    if upload.size > MAX_PHOTO_BYTES:
        raise ValidationError({'photo': 'The photo must be 5 MB or smaller.'})
    try:
        image = Image.open(upload, formats=['JPEG', 'PNG', 'WEBP'])
        if image.width * image.height > MAX_PIXELS:
            raise ValidationError({'photo': 'That picture is too large. Use a smaller one.'})
        image = ImageOps.exif_transpose(image).convert('RGBA')
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError):
        raise ValidationError({'photo': 'Upload a JPG, PNG or WebP picture.'})
    flat = Image.new('RGB', image.size, 'white')  # transparent areas become white, not black
    flat.paste(image, mask=image.getchannel('A'))
    out = io.BytesIO()
    ImageOps.fit(flat, (SIDE, SIDE)).save(out, 'JPEG', quality=85)
    return out.getvalue()


class MyPhotoView(APIView):
    """The signed-in counsellor adds, replaces or removes their own photo."""
    permission_classes = [IsCounselor]
    parser_classes = [MultiPartParser]

    def post(self, request):
        upload = request.FILES.get('photo')
        if not upload:
            raise ValidationError({'photo': 'Choose a picture.'})
        profile = request.user.counselor_profile
        profile.photo_data = square_jpeg(upload)
        profile.photo_updated_at = timezone.now()
        profile.save(update_fields=['photo_data', 'photo_updated_at', 'updated_at'])
        return Response({'avatar': photo_path(profile)})

    def delete(self, request):
        profile = request.user.counselor_profile
        profile.photo_data = None
        profile.photo_updated_at = None
        profile.save(update_fields=['photo_data', 'photo_updated_at', 'updated_at'])
        return Response(status=status.HTTP_204_NO_CONTENT)


class CounselorPhotoView(APIView):
    """Public, because an <img> tag cannot send a sign-in token. Verified counsellors only."""
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_classes = []

    def get(self, request, counselor_id):
        profile = get_object_or_404(
            CounselorProfile, id=counselor_id, license_verified=True,
            user__is_active=True, photo_updated_at__isnull=False)
        response = HttpResponse(bytes(profile.photo_data), content_type='image/jpeg')
        response['X-Content-Type-Options'] = 'nosniff'
        response['Cache-Control'] = 'public, max-age=86400'
        return response
