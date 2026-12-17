# Contributors screen

The drawer's Contributors item opens `/contributors`, a public page (guests can open
it too) that lists the people who build Candle.

The list is bundled with the app in `frontend/app/assets/contributors.json`, so it
works offline and needs no API. Each entry has `name`, `github` (login), optional
`role` (free text, shown as written, not translated) and optional `avatarUrl`
(HTTPS only). Contributors add themselves in their first pull request
(see `CONTRIBUTING.md` and the PR template).

Parsing (`features/contributors/data/contributors_json.dart`) never throws: entries
without a name or with an invalid GitHub login are skipped, other avatar schemes are
dropped, and a malformed or missing file shows the empty state. Avatars load from the
network; offline or on error the first letter of the name is shown. Tapping a row
opens the GitHub profile in the browser.

Fetching contributors from the GitHub API is out of scope for now (rate limits,
would need a backend proxy).

Tests: `test/features/contributors/`.
