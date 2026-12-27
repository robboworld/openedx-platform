/**
 * Copyright (C) 2026 Robbo <https://robbo.ru>
 * SPDX-License-Identifier: AGPL-3.0-only
 * Part of the Robbo Open edX distribution. See NOTICE at repository root.
 */
(function () {
  'use strict';

  var script = document.currentScript;
  if (!script || document.getElementById('robbo-resume-lesson')) {
    return;
  }
  var lmsUrl = script.getAttribute('data-lms-url') || window.location.origin;
  var lang = script.getAttribute('data-lang') || 'ru';
  var api = lmsUrl + '/api/robbo/v1/resume-lesson/';
  var style = document.createElement('style');
  style.textContent = [
    '#robbo-resume-lesson {',
    '  --resume-offset: 1rem;',
    '  position: fixed; inset-inline-end: max(var(--resume-offset), env(safe-area-inset-right));',
    '  bottom: max(var(--resume-offset), env(safe-area-inset-bottom)); z-index: 1030;',
    '  display: inline-flex; align-items: center; justify-content: center;',
    '  box-sizing: border-box; min-height: 44px; max-width: calc(100% - 2 * var(--resume-offset));',
    '  padding: .65rem 1.25rem; border-radius: 999px; background: #00873a;',
    '  color: #fff; font-family: inherit;',
    '  font-size: 1rem; font-weight: 600; line-height: 1.35;',
    '  text-align: center; text-decoration: none; overflow-wrap: anywhere;',
    '  box-shadow: 0 3px 12px rgba(0, 0, 0, .18);',
    '}',
    '#robbo-resume-lesson[hidden] { display: none; }',
    '#robbo-resume-lesson:hover, #robbo-resume-lesson:active { background: #00752f; color: #fff; text-decoration: none; }',
    '#robbo-resume-lesson:focus-visible { outline: 3px solid #222; outline-offset: 3px; }',
  ].join('\n');
  document.head.appendChild(style);

  var button = document.createElement('a');
  button.id = 'robbo-resume-lesson';
  button.className = 'robbo-resume-lesson';
  button.textContent = lang.split('-')[0] === 'ru' ? 'Продолжить урок' : 'Continue lesson';
  button.href = api + 'continue/';
  button.hidden = true;
  document.body.appendChild(button);

  var revision = 0;
  var lastPath = window.location.pathname;
  function refresh() {
    var current = ++revision;
    var path = window.location.pathname;
    // Do not cover exercise controls while a unit is already open.
    var inLesson = /^\/learning\/course\/[^/]+\/[^/]+\/[^/]+\/?$/.test(path);
    if (inLesson || !/^\/(courses|dashboard|learner-dashboard|learning|account|profile|u|discussions|practice)(\/|$)/.test(path)) {
      button.hidden = true;
      return;
    }
    fetch(api, {credentials: 'include', headers: {Accept: 'application/json'}, cache: 'no-store'})
      .then(function (response) { return response.ok ? response.json() : {}; })
      .then(function (data) {
        if (current === revision) {
          button.hidden = !data.url;
        }
      })
      .catch(function () {
        if (current === revision) {
          button.hidden = true;
        }
      });
  }

  // MFE navigation uses history without reloading the shared header.
  new MutationObserver(function () {
    if (lastPath !== window.location.pathname) {
      lastPath = window.location.pathname;
      refresh();
    }
  }).observe(document.body, {childList: true, subtree: true});
  window.addEventListener('pageshow', refresh);
  window.addEventListener('focus', refresh);
  window.addEventListener('popstate', refresh);
  refresh();
}());
