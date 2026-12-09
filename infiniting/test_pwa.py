import json

from django.test import TestCase
from django.urls import reverse


class PwaTests(TestCase):
    def test_manifest_is_installable(self):
        response = self.client.get(reverse('pwa-manifest'))
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/manifest+json')
        manifest = json.loads(response.content)
        self.assertEqual(manifest['display'], 'standalone')
        self.assertEqual(manifest['scope'], '/')
        self.assertTrue(manifest['start_url'].startswith(reverse('photo-home')))
        sizes = {icon['sizes'] for icon in manifest['icons']}
        self.assertTrue({'192x192', '512x512'} <= sizes)
        self.assertIn('maskable', {icon['purpose'] for icon in manifest['icons']})

    def test_service_worker_is_served_from_the_root(self):
        response = self.client.get('/sw.js')
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Content-Type'], 'application/javascript')
        self.assertIn('no-cache', response['Cache-Control'])
        body = response.content.decode()
        self.assertIn(reverse('pwa-offline'), body)
        self.assertNotIn('{{', body)
        self.assertNotIn('{%', body)

    def test_offline_page(self):
        response = self.client.get(reverse('pwa-offline'))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Няма връзка')

    def test_pages_link_the_manifest_and_register_the_worker(self):
        response = self.client.get(reverse('photo-home'))
        self.assertContains(response, 'rel="manifest"')
        self.assertContains(response, 'js/pwa.')  # hashed name in production
        self.assertContains(response, 'id="pwa-install"')
