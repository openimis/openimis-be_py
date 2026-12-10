"""openIMIS URL Configuration

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/2.1/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path
from django.views.decorators.csrf import csrf_exempt
from .views import OpenIMISGraphQLView
from graphql_jwt.decorators import jwt_cookie
from health_check.views import HealthCheckView


from .openimisurls import openimis_urls
from .settings import SITE_ROOT, DEBUG

try:
    from core.auth.admin_login import admin_login_redirect
except ImportError:
    # An older core has no redirect; the admin keeps its own login form.
    admin_login_redirect = None

urlpatterns = []

if admin_login_redirect:
    # Ahead of admin.site.urls: Django resolves in order, so this shadows
    # AdminSite's own "login/" while reverse("admin:login") still produces
    # this very path.
    urlpatterns.append(path("%sadmin/login/" % SITE_ROOT(), admin_login_redirect))

urlpatterns += [
    path("%sadmin/" % SITE_ROOT(), admin.site.urls),
    path(
        "%sgraphql" % SITE_ROOT(),
        csrf_exempt(jwt_cookie(OpenIMISGraphQLView.as_view(graphiql=DEBUG))),
    ),
    path(
        "ht/",
        HealthCheckView.as_view(
            checks=[
                "health_check.checks.Database",
                "health_check.checks.Cache",
                "health_check.checks.Storage",
            ]
        ),
        name="health_check_home",
    ),
] + openimis_urls()
