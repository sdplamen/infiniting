"""
Progressive Web App: the web app manifest, the service worker and its offline page.

The service worker is served from the site root (/sw.js) rather than /static/,
because a worker only controls pages under the path it is served from.
"""
import hashlib

from django.conf import settings
from django.shortcuts import render
from django.templatetags.static import static
from django.http import JsonResponse
from django.urls import reverse
from django.views.decorators.cache import cache_control
from django.views.decorators.http import require_GET

THEME_COLOR = '#002F5B'


@require_GET
@cache_control(max_age=86400, public=True)
def manifest(request):
    data = {
        'id': '/',
        'name': 'Infiniting – Магнум Фотография',
        'short_name': 'Infiniting',
        'description': 'Социална мрежа за Магнум фотография',
        'lang': 'bg',
        'dir': 'ltr',
        'start_url': reverse('photo-home') + '?source=pwa',
        'scope': '/',
        'display': 'standalone',
        'orientation': 'any',
        'background_color': THEME_COLOR,
        'theme_color': THEME_COLOR,
        'categories': ['photo', 'social'],
        'icons': [
            {'src': static('images/pwa/icon-192.png'), 'sizes': '192x192', 'type': 'image/png', 'purpose': 'any'},
            {'src': static('images/pwa/icon-512.png'), 'sizes': '512x512', 'type': 'image/png', 'purpose': 'any'},
            {'src': static('images/pwa/icon-maskable-512.png'), 'sizes': '512x512', 'type': 'image/png',
             'purpose': 'maskable'},
        ],
        'shortcuts': [
            {'name': 'Качи снимка', 'url': reverse('photo-create'),
             'icons': [{'src': static('images/pwa/icon-192.png'), 'sizes': '192x192'}]},
            {'name': 'Запазени снимки', 'url': reverse('photo-saved'),
             'icons': [{'src': static('images/pwa/icon-192.png'), 'sizes': '192x192'}]},
        ],
    }
    return JsonResponse(data, content_type='application/manifest+json', json_dumps_params={'ensure_ascii': False})


def _precache_urls():
    return [
        reverse('pwa-offline'),
        static('images/infinity.png'),
        static('images/pwa/icon-192.png'),
        static('images/pwa/icon-512.png'),
    ]


@require_GET
@cache_control(no_cache=True)
def service_worker(request):
    precache = _precache_urls()
    # the cache name changes whenever a precached (hashed) static name changes,
    # so a new deploy installs a new worker and drops the old caches
    version = hashlib.sha256('\n'.join(precache).encode()).hexdigest()[:12]
    return render(
        request,
        'pwa/sw.js',
        {'precache': precache, 'version': version, 'offline_url': reverse('pwa-offline'),
         'static_prefix': settings.STATIC_URL},
        content_type='application/javascript',
    )


@require_GET
def offline(request):
    return render(request, 'pwa/offline.html', {'theme_color': THEME_COLOR})
