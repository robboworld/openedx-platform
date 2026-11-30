/**
 * Copyright (C) 2026 Robbo <https://robbo.ru>
 * SPDX-License-Identifier: AGPL-3.0-only
 *
 * Part of the Robbo Open edX distribution. See NOTICE at edx-platform repository root.
 *
 * «Отправить письмо ещё раз» for accounts not activated yet (_robbo_resend_activation.html).
 */
(function () {
  'use strict';

  // One letter a minute is enough: a second click would only send a duplicate.
  var PAUSE_MS = 60000;

  function getCookie(name) {
    var found = document.cookie.split(';').filter(function (cookie) {
      return cookie.trim().indexOf(name + '=') === 0;
    })[0];
    return found ? decodeURIComponent(found.trim().substring(name.length + 1)) : '';
  }

  function resend(btn) {
    var status = btn.parentNode.querySelector('[role="status"]');

    function finish(message, state) {
      btn.textContent = btn.getAttribute('data-label');
      if (status) {
        status.textContent = message;
        status.setAttribute('data-state', state);
      }
      window.setTimeout(function () {
        btn.disabled = false;
      }, state === 'sent' ? PAUSE_MS : 0);
    }

    btn.disabled = true;
    btn.textContent = btn.getAttribute('data-sending');
    if (status) {
      status.textContent = '';
    }
    fetch(btn.getAttribute('data-url'), {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': getCookie('csrftoken') }
    }).then(function (response) {
      if (!response.ok) {
        throw new Error(String(response.status));
      }
      finish(btn.getAttribute('data-sent'), 'sent');
    }).catch(function () {
      finish(btn.getAttribute('data-error'), 'error');
    });
  }

  document.addEventListener('click', function (e) {
    var btn = e.target && e.target.closest && e.target.closest('[data-robbo-resend-activation]');
    if (btn) {
      resend(btn);
    }
  });
}());
