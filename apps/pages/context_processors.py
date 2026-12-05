from django.conf import settings


def site(request):
    return {"source_url": settings.SOURCE_URL}
