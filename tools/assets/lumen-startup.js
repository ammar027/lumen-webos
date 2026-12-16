(function () {
  var root = document.documentElement;
  root.classList.add('lumen-starting');
  var plain = false, readyAt, timer;
  var fallback = setTimeout(show, 8000);
  function show() {
    window.removeEventListener('lumen-apps-ready', onReady);
    clearInterval(timer);
    clearTimeout(fallback);
    root.classList.remove('lumen-starting');
  }
  function check() {
    var wallpaperReady = plain || root.classList.contains('wp-image');
    var video = document.getElementById('bgvideo');
    if (video && video.readyState >= 2) wallpaperReady = true;
    if (Date.now() - readyAt >= 2000) return show();
    if (!wallpaperReady) return;
    var images = document.querySelectorAll('.tile__image');
    if (Array.prototype.every.call(images, function (image) { return image.complete; })) show();
  }
  function onReady(event) {
    window.removeEventListener('lumen-apps-ready', onReady);
    plain = event.detail && event.detail.plain;
    readyAt = Date.now();
    // The tiles have mounted. Only pending images or video need another check.
    timer = setInterval(check, 100);
    check();
  }
  window.addEventListener('lumen-apps-ready', onReady);
})();
