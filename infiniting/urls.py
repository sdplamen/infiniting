"""
URL configuration for infiniting project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.0/topics/http/urls/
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
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from drf_spectacular.views import SpectacularAPIView, SpectacularRedocView, SpectacularSwaggerView
from infiniting import pwa
from users import views as user_views

urlpatterns = [
    path('admin/', admin.site.urls),
    # PWA: the worker must sit at the root to control every page
    path('sw.js', pwa.service_worker, name='pwa-service-worker'),
    path('manifest.webmanifest', pwa.manifest, name='pwa-manifest'),
    path('offline/', pwa.offline, name='pwa-offline'),
    path('', include('photos.urls')),
    path('users/', include('users.urls')),
    path('groups/', include('groups.urls')),
    path('articles/', include('articles.urls')),
    path('auctions/', include('auctions.urls')),
    path('essays/', include('essays.urls')),
    path('accounts/', include('django.contrib.auth.urls')),
    path('accounts/register/', user_views.UserRegisterView.as_view(), name='register'),
    path('api/schema/', SpectacularAPIView.as_view(), name='schema'),
    path('api/schema/swagger-ui/', SpectacularSwaggerView.as_view(url_name='schema'), name='swagger-ui'),
    path('api/schema/redoc/', SpectacularRedocView.as_view(url_name='schema'), name='redoc'),
    path('api/', include('mobileAPI.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

if getattr(settings, 'DEBUG_TOOLBAR', False):
    urlpatterns += [path('__debug__/', include('debug_toolbar.urls'))]

