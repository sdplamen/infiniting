// Registers the service worker and shows the "install app" button where the browser offers it.
(function () {
  if ('serviceWorker' in navigator) {
    window.addEventListener('load', function () {
      navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(function (error) {
        console.warn('Service worker registration failed:', error);
      });
    });
  }

  var deferredPrompt = null;
  var item = document.getElementById('pwa-install-item');
  var button = document.getElementById('pwa-install');
  if (!item || !button) return;

  // Chrome, Edge and Android: the browser hands us its install prompt
  window.addEventListener('beforeinstallprompt', function (event) {
    event.preventDefault();
    deferredPrompt = event;
    item.hidden = false;
  });

  button.addEventListener('click', function () {
    if (!deferredPrompt) return;
    deferredPrompt.prompt();
    deferredPrompt.userChoice.finally(function () {
      deferredPrompt = null;
      item.hidden = true;
    });
  });

  window.addEventListener('appinstalled', function () {
    deferredPrompt = null;
    item.hidden = true;
  });
})();
