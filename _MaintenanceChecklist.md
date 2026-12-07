# Maintenance Checklist

*Rewritten Aug 29, 2026, to match the current stack (see `CLAUDE.md` for the
full architecture). The Minima/Sass/Docker-era version of this doc described
infrastructure that no longer exists; git history has it if you ever need it.*

## Every few months

- [ ] **Check GitHub Actions** — visit the [Actions tab](https://github.com/ibeatty/marjoriebagley/actions)
  and confirm recent deploys (including the weekly Monday cron rebuild) are
  green. A red run usually means an upstream dependency shifted; the error
  log is normally enough to diagnose.
- [ ] **Look at the live site** — https://ianbeatty.com/marjoriebagley/
  (or the eventual marjoriebagley.com after the DreamHost cutover). Desktop
  and phone width both; check `/admin/` still loads to a sign-in screen.
- [ ] **Skim Sveltia CMS's release notes** — https://github.com/sveltia/sveltia-cms/releases.
  It updates almost daily; the admin panel loads `@^5` (`admin/index.html`),
  so minor and security releases arrive automatically but a breaking 6.0
  won't. When a 6.0 ships, read its migration notes, then bump `^5` → `^6`.
  A config-schema change is still possible within 5.x. If `/admin/`
  ever shows a config error, the message names the exact field to fix (this
  happened once already — a widget type was renamed; see git log for
  `admin/config.yml`).

## Annually (or when something looks off)

- [ ] **Check Ruby's EOL status** — https://endoflife.date/ruby. The CI
  workflow (`.github/workflows/jekyll.yml`) pins a specific version; bump it
  before that version goes EOL, not after (a past-EOL Ruby was found and
  fixed Aug 2026 — it had quietly gone unsupported five months earlier).
  Match the local Homebrew Ruby version too, so CI and local dev don't drift.
- [ ] **Check Jekyll's changelog** — https://jekyllrb.com/news/. The Gemfile
  pins `~> 4.3`, which floats up through the 4.x line automatically; only a
  5.x release (not yet scheduled) would need a deliberate, tested migration.
- [ ] **Merge Dependabot's GitHub Actions PRs** when they appear (monthly at
  most; `.github/dependabot.yml`). They only fire for new major versions.
  Skim the release notes, merge on github.com, check the next deploy is
  green. This replaces the manual check below, kept for reference.
- [ ] *(Manual fallback)* **Check the pinned GitHub Actions** — `actions/checkout`,
  `actions/configure-pages`, `actions/upload-pages-artifact`,
  `actions/deploy-pages` in the workflow file. Look at each one's releases
  page for its current major version; bumping is usually safe for a simple
  build-and-deploy workflow like this one, but skim the release notes first.
  (`ruby/setup-ruby` is intentionally left at `@v1` — the maintainers
  document that as a permanent floating tag, not a version to bump.)

## Security

- `.github/dependabot.yml` (Dec 2026) covers GitHub Actions version updates.
  The one-time repo-settings toggles (Dependabot *alerts*, secret scanning,
  push protection) and account 2FA are in Ian's checklist in
  `_SecurityAudit.md`.
- [ ] **Yearly:** re-run a security review against `_SecurityAudit.md`
  (and once right after the marjoriebagley.com cutover).

## If the build fails

1. Check the Actions tab's error log — it's almost always specific enough to
   act on directly.
2. Reproduce locally: `make build` (see `CLAUDE.md` for the dev workflow).
3. Check what actually changed — a content edit, a dependency bump, or an
   upstream shift (Sveltia, a GitHub Actions runner image, GSO's own site
   for the scraper).

## Key files

- `_config.yml` — Jekyll configuration
- `Gemfile` — Ruby gem versions
- `.github/workflows/jekyll.yml` — build + deploy + weekly cron
- `assets/css/main.css` — all styles; the palette token block is at the top
- `admin/config.yml` — Sveltia CMS schema (must stay in sync with `_events/`
  front matter and any page's `nav_title`/`permalink` — a rename that misses
  this file is a real bug that happened once already)
- `CLAUDE.md` — the canonical description of how everything fits together
