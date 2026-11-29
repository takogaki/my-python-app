from django.conf import settings


def external_ads(request):
    return {"external_ads_enabled": settings.EXTERNAL_ADS_ENABLED}
