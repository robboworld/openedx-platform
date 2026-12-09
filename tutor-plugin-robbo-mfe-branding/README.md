# Плагин Tutor: брендинг MFE Robbo

Патчит [tutor-mfe](https://github.com/overhangio/tutor-mfe), чтобы MFE получали
логотипы Robbo и CSS темы Paragon (только light) из LMS config API, а
**header/footer Indigo** перекрашивались под LMS `robbo-theme` через
`robbo-mfe-shell.css`, внедряемый при **`tutor images build mfe`**.

**Authoring (Studio), обсуждения, ORA grading:** при сборке образа эти MFE ставят локальный
brand-пакет `robbo-brand-openedx` как `@edx/brand` (`$primary: #00af41`). После правок brand SCSS
пересоберите `mfe`.

## Документация

- **[PRODUCTION.md](docs/PRODUCTION.md)** — блок **«Скопировать в чат Cursor»**
  для одношаговой настройки; справочник оператора (классы A/B/C, продакшен).
  Правило Cursor:
  [.cursor/rules/openedx-tutor-robbo.mdc](../.cursor/rules/openedx-tutor-robbo.mdc).

## Установка

Из корня репозитория `openedx-platform`:

```bash
pip install -e ./tutor-plugin-robbo-mfe-branding
tutor plugins enable robbo-mfe-branding
tutor config save
```

Если используете tutor-indigo и хотите скрыть переключатель темы на LMS/MFE,
в `config.yml` задайте `INDIGO_ENABLE_DARK_TOGGLE: false`.

Перегенерируйте env, **пересоберите образ MFE** (brand Authoring + shell CSS
запекаются), перезапустите:

```bash
tutor config save
tutor images build mfe
tutor local launch   # или: tutor dev restart mfe
```

Изменения только runtime (`MFE_CONFIG`, URL логотипов) не требуют пересборки MFE;
цвет primary Authoring и overrides shell header/footer — требуют.

## Что делает

- **`mfe-dockerfile-post-npm-install-{authoring,discussions,ora-grading,communications}`**: `COPY` +
  `npm install @edx/brand@file:…/robbo-brand-openedx` (зелёные токены Paragon)
- **`mfe-lms-development-settings`**: `LOGO_*`, `FAVICON_URL` на
  `http://{{ LMS_HOST }}:8000/static/robbo-theme/...`
- **`mfe-lms-production-settings`**: те же пути с `http(s)://{{ LMS_HOST }}`
  (без порта)
- **`mfe-lms-common-settings`**: `PARAGON_THEME_URLS` только с `light`
  (ядро Paragon с jsDelivr, wildcard `$paragonVersion`; `brandOverride` —
  `paragon-brand-robbo.css` из `robbo-theme`)
- **`mfe-lms-{development,production}-settings`**: gradebook, communications и
  ora-grading (Paragon 22.17.0, на jsDelivr его `core`/`light` — 404) получают те же URL, но
  `default` — пустой `data:text/css,`. Иначе `AppProvider` держит белую страницу,
  пока jsDelivr не ответит (из России — десятки секунд). Authoring (Paragon
  23.20.3) получает только `brandOverride`, без `default`: frontend-platform 8.x
  тогда берёт ядро и `light` из своего dist (`PARAGON_THEME.paragon.themeUrls`
  в `index.html`), вид тот же, что с CDN. Bind-mounted MFE —
  `PARAGON_THEME_URLS: None` (`openedx-lms-*-settings`)
- **`openedx-cms-common-settings`**: `FEATURES["STUDIO_REQUEST_EMAIL"]` из
  `ROBBO_STUDIO_REQUEST_EMAIL` (по умолчанию `CONTACT_EMAIL`). На этот адрес Studio
  присылает заявку «Запросить права автора курсов» со ссылкой на
  `/admin/course_creators/coursecreator/`; он же указан как контакт в письмах автору
  об отказе и отзыве прав. Пустой адрес — заявка остаётся в `pending`, письмо не уходит
- **`caddyfile`**: каждый хост из `ROBBO_REDIRECT_HOSTS` (по умолчанию `[]`)
  отвечает постоянным редиректом (301) на `LMS_HOST` с тем же путём и параметрами;
  сертификат для него Caddy получает сам. На online — `ROBBO_REDIRECT_HOSTS:
  [edu.robbo.ru]`. Блоки, вписанные в `env/apps/caddy/Caddyfile` руками,
  `tutor config save` стирает
