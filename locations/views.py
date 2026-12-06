import json

from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET, require_POST

from .models import UserLocation
from videos.recruit_areas import municipality_label
from videos.recruit_access import PREFECTURES
from videos.recruit_discovery import discover_recruits


# ==================================================
# 📍 現在地を保存
# ==================================================

@login_required
@require_POST
def update_location(request):

    try:

        data = json.loads(request.body)

        if not isinstance(data, dict):
            raise ValueError
        coordinates = (data.get("latitude"), data.get("longitude"))
        if any(isinstance(coordinate, bool) for coordinate in coordinates):
            raise ValueError
        latitude, longitude = map(float, coordinates)

    except (TypeError, ValueError, OverflowError, RecursionError):

        return JsonResponse(
            {
                "success": False,
                "error": "位置情報が正しくありません。",
            },
            status=400,
        )


    # ==================================================
    # GPSとして現実的な範囲か確認
    # ==================================================

    if not -90 <= latitude <= 90:

        return JsonResponse(
            {
                "success": False,
                "error": "緯度が不正です。",
            },
            status=400,
        )


    if not -180 <= longitude <= 180:

        return JsonResponse(
            {
                "success": False,
                "error": "経度が不正です。",
            },
            status=400,
        )


    # ==================================================
    # 📍 UserLocationを更新
    # ==================================================

    location, created = UserLocation.objects.update_or_create(

        user=request.user,

        defaults={
            "latitude": latitude,
            "longitude": longitude,
            "is_active": True,
        },

    )


    return JsonResponse(
        {
            "success": True,
            "created": created,
            "latitude": location.latitude,
            "longitude": location.longitude,
        }
    )


# ==================================================
# 📍 近くの募集
# ==================================================

@never_cache
@login_required
@require_GET
def nearby_recruits(request):
    prefecture = request.GET.get("prefecture")
    if prefecture not in PREFECTURES:
        return JsonResponse({"success": False, "message": "都道府県を選択してください。"}, status=400)

    municipality = request.GET.get("municipality", "")
    if municipality and not municipality_label(municipality, prefecture):
        return JsonResponse({"success": False, "message": "市区町村を確認してください。"}, status=400)
    queryset = discover_recruits(request.user)
    if municipality:
        queryset = queryset.filter(municipality=municipality)
    recruits = (
        queryset
        .filter(prefecture=prefecture, status="open")
        .order_by("-created_at", "-pk")
        .values("id", "title", "prefecture")[:30]
    )
    results = list(recruits)
    if municipality:
        for result in results:
            result["municipality"] = municipality
    return JsonResponse({"success": True, "results": results})
