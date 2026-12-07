---
name: add-i18n-string
description: Add or change any user-visible text in JobPilot in both Hebrew and English (messages JSON, API errors, UI labels, prompts with language directive, RTL). Use for every new string shown to a user.
---
# Add an i18n string (he + en)

Reference code: `examples/ex07_i18n_hebrew.py` (detect_language, resolve_language, t, html_dir, language_directive, normalize_hebrew).

## Steps
1. Add the SAME key to `app/i18n/messages/he.json` and `en.json` (natural Hebrew, not machine-literal).
2. Use `t(key, lang, **params)` in code; never hard-code UI text in routes/nodes.
3. API errors: stable English `code` + translated `message`.
4. Prompts: `app/prompts/<version>/<name>.<lang>.md`; append `language_directive(lang)`; keep tech terms/ids in English.
5. UI: `<html lang dir>` switches (`rtl` for he); `dir="auto"` on user bubbles; code/URLs/ids `dir="ltr"`; CSS logical properties.
6. Tests: key parity (empty diff), translation with params, API returns he/en message for `lang=he|en`.
