"""Shared PostgreSQL throttle for both staff and portal password forms."""

import time
from django.conf import settings
from django.db import connection
from django.http import HttpResponse
from .models import LoginBucket


class LoginThrottle:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if (
            settings.USE_POSTGRES
            and request.method == "POST"
            and request.path in ("/login/", "/portal/login/")
        ):
            source = (
                request.META.get("REMOTE_ADDR", "unknown")
                if settings.LOCAL
                else request.META.get("HTTP_X_REAL_IP", "unknown")
            )
            window = int(time.time()) // 300
            with connection.cursor() as cursor:
                cursor.execute(
                    """INSERT INTO console_loginbucket (source,"window",attempts)
                  VALUES (%s,%s,1)
                  ON CONFLICT (source) DO UPDATE SET
                  attempts=CASE WHEN console_loginbucket."window"=excluded."window" THEN console_loginbucket.attempts+1 ELSE 1 END,
                  "window"=excluded."window" RETURNING attempts""",
                    [source[:64], window],
                )
                attempts = cursor.fetchone()[0]
            if attempts == 1:
                LoginBucket.objects.filter(window__lt=window - 1).delete()
            if attempts > 30:
                return HttpResponse(
                    "Too many sign-in attempts. Try again in five minutes.",
                    status=429,
                    headers={"Retry-After": "300"},
                )
        response = self.get_response(request)
        if request.user.is_authenticated and not request.path.startswith(("/static/", "/assets/")):
            response["Cache-Control"] = "private, no-store"
        return response
