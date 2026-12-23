/**
 * Copyright (C) 2026 Robbo <https://robbo.ru>
 * SPDX-License-Identifier: AGPL-3.0-only
 * Part of the Robbo Open edX distribution. See NOTICE at repository root.
 */
(function () {
  'use strict';
  var script = document.currentScript;
  if (!script || document.getElementById('robbo-practice-entry-style')) {
    return;
  }
  var lmsUrl = script.getAttribute('data-lms-url') || window.location.origin;
  var lang = script.getAttribute('data-lang') || 'ru';
  var style = document.createElement('style');
  style.id = 'robbo-practice-entry-style';
  style.textContent = [
    '.robbo-practice-entry { display: flex; margin: .75rem 0 1rem; }',
    '#robbo-practice-entry-link { box-sizing: border-box; display: inline-flex; align-items: center;',
    '  justify-content: center; min-height: 44px; padding: .65rem 1.25rem; border-radius: 999px;',
    '  background: #00873a; color: #fff; font-family: inherit; font-size: 1rem;',
    '  font-weight: 600; line-height: 1.35; text-align: center; text-decoration: none; }',
    '#robbo-practice-entry-link:hover, #robbo-practice-entry-link:active { background: #00752f; color: #fff; }',
    '#robbo-practice-entry-link:focus-visible { outline: 3px solid #222; outline-offset: 3px; }',
  ].join('\n');
  document.head.appendChild(style);

  function mount() {
    if (document.getElementById('robbo-practice-entry-link')) {
      return;
    }
    var heading = document.querySelector('.course-list-heading-container');
    var catalog = document.querySelector('.robbo-courses-catalog__wrap');
    if (!heading && !catalog) {
      return;
    }
    var row = document.createElement('div');
    row.className = 'robbo-practice-entry';
    var link = document.createElement('a');
    link.id = 'robbo-practice-entry-link';
    link.href = lmsUrl + '/practice/';
    link.textContent = lang.split('-')[0] === 'ru' ? 'Повторить пройденное' : 'Review completed topics';
    row.appendChild(link);
    if (heading) {
      heading.insertAdjacentElement('afterend', row);
    } else {
      catalog.prepend(row);
    }
  }
  // The learner dashboard renders its course list asynchronously.
  new MutationObserver(mount).observe(document.body, {childList: true, subtree: true});
  mount();
}());
