/* MedSumAI shared behaviour: light/dark theme, evidence marks, and the link between a claim and its source.
   Load in <head> (no defer) so the saved theme is applied before first paint.
   Every page uses the same storage key ('theme'), so a choice made on one page carries to all of them. */
(function () {
  var KEY = 'theme';
  var root = document.documentElement;

  function read() {
    try {
      // 'msai_theme' was the key Methodology used on its own; honour it once so nobody loses their choice.
      return localStorage.getItem(KEY) || localStorage.getItem('msai_theme');
    } catch (e) { return null; }
  }
  function write(value) {
    try { localStorage.setItem(KEY, value); } catch (e) {}
  }
  function paint() {
    var dark = root.getAttribute('data-theme') === 'dark';
    var buttons = document.querySelectorAll('.theme-toggle');
    for (var i = 0; i < buttons.length; i++) {
      buttons[i].setAttribute('aria-pressed', dark ? 'true' : 'false');
    }
  }
  function toggleTheme() {
    var next = root.getAttribute('data-theme') === 'dark' ? 'light' : 'dark';
    if (next === 'dark') root.setAttribute('data-theme', 'dark'); else root.removeAttribute('data-theme');
    write(next);
    paint();
  }

  if (read() === 'dark') root.setAttribute('data-theme', 'dark');
  window.toggleTheme = toggleTheme; // kept for any inline onclick="toggleTheme()"

  document.addEventListener('DOMContentLoaded', function () {
    var buttons = document.querySelectorAll('.theme-toggle');
    for (var i = 0; i < buttons.length; i++) {
      if (!buttons[i].hasAttribute('onclick')) buttons[i].addEventListener('click', toggleTheme);
    }
    paint();
  });

  // The shape a forest plot gives a kind of study (.ev in site.css; EVIDENCE in tools/build_topics.py is the same list).
  // It gets PubMed's labels on the home page and the AI's own wording on Compare, so it matches on words.
  window.evMark = function (type) {
    var t = String(type || '').toLowerCase(), mark = document.createElement('span');
    mark.className = 'ev ev-' + (/meta-analy|systematic review/.test(t) ? 'pooled'
      : /review/.test(t) ? 'other'
      : /observational|cohort|case.control|cross.sectional/.test(t) ? 'observational'
      : /randomi[sz]ed|\brct\b|clinical trial|controlled trial/.test(t) ? 'trial' : 'other');
    mark.setAttribute('aria-hidden', 'true');
    return mark;
  };

  // Claims and sources share a data-src number inside a [data-trace] block. Point at, focus or tap one and both light up.
  // data-trace="keep" leaves the last pair lit (the home page example starts with one).
  function trace(e) {
    var hit = e.type !== 'focusout' && e.target.closest ? e.target.closest('[data-src]') : null;
    var scope = hit && hit.closest('[data-trace]');
    document.querySelectorAll('[data-trace]').forEach(function (block) {
      if (block !== scope && block.getAttribute('data-trace') === 'keep') return;
      block.querySelectorAll('.lit').forEach(function (el) { el.classList.remove('lit'); });
    });
    if (!scope) return;
    scope.querySelectorAll('[data-src="' + hit.getAttribute('data-src') + '"]').forEach(function (el) {
      el.classList.add('lit');
      var panel = el !== hit && el.closest('.sources-panel');
      if (panel && panel.scrollHeight > panel.clientHeight) panel.scrollTo({ top: el.offsetTop - panel.clientHeight / 3 });
    });
  }
  ['pointerover', 'focusin', 'focusout'].forEach(function (type) { document.addEventListener(type, trace); });
})();
