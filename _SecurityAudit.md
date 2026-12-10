# Security audit — December 2026

*Audited 2026-12-07 (Claude, for Ian). Covers this repo, its CI, the
Sveltia CMS setup, and the old DreamHost site, with an eye on the
marjoriebagley.com cutover. Re-audit after the cutover and roughly yearly.*

**Bottom line:** the static site itself is low-risk (no JavaScript, no
forms, no third-party requests, no secrets in git history, no known gem
vulnerabilities). The real risk sits around it: the **CMS sign-in token**,
the **abandoned WordPress site** still on DreamHost, and the **accounts**
(GitHub, Cloudflare, DreamHost) that control everything.

## What could not be checked from the audit environment

Repo settings (branch protection, Dependabot/secret-scanning toggles, Pages
"Enforce HTTPS"), live HTTP headers, and DNS for both domains were
unreachable from the cloud session. They are listed as checklist items for
Ian below, not as findings.

## Findings, ranked

### High

**H1. The Sveltia sign-in token can write to *all* of Ian's repos, and lives
in the browser on a shared origin.** The auth worker is a GitHub *OAuth App*,
whose default scope is `repo,user` (verified in `sveltia-cms-auth`'s source):
full read/write on every repo Ian can access, private ones included. Sveltia
stores that token in the browser's localStorage for `https://ianbeatty.com`,
an origin shared by **every** GitHub Pages project site of Ian's. Anything
that runs script there can read it: a compromised Sveltia release from
unpkg (npm supply-chain compromises were common in 2025), or any JS on any
other project site under ianbeatty.com.
*Mitigating:* Sveltia publishes to npm via GitHub trusted publishing with
SLSA provenance (verified for 5.6.4), which closes off the stolen-npm-token
route.
*Fixes (Ian):*
1. **Switch the worker to a GitHub App** installed only on
   `ibeatty/marjoriebagley`. Sveltia's GitHub-backend docs say the
   authenticator supports this: tokens are then limited to this repo and
   expire (auto-renewed). Biggest single risk reduction; follow the current
   `sveltia-cms-auth` README.
2. Until then, use **Sign Out** in `/admin/` after each session (removes
   the stored token).
3. At cutover `/admin/` moves to its own origin (marjoriebagley.com); then
   drop `ianbeatty.com` from the worker's `ALLOWED_DOMAINS`.

**H2. The old WordPress site is the largest live attack surface.**
marjoriebagley.com runs WordPress (generator tag: 7.1.5, so core looks
auto-updated) with a public `wp-login.php`, content untouched since 2015, and
unknown plugins/themes. A compromise there means defacement or malware
under Marjorie's name, and possibly a foothold in the DreamHost account that
also holds the domain registration and DNS. *Fix:* the cutover below
removes it. *Until then:* confirm DreamHost auto-updates are on for core,
plugins and themes; give the WP admin a strong unique password; delete
unused plugins, themes and users.

### Medium

**M1. Account security is the real perimeter (Ian to verify).** Whoever
controls GitHub `ibeatty`, the Cloudflare account (auth worker + preview
Pages), or the DreamHost account (registrar + DNS) controls the site. All
three need 2FA, ideally a passkey or TOTP rather than SMS, plus saved
recovery codes. At DreamHost: registrar lock on, auto-renew on (expires
2027-03-18), and a current contact email.

**M2. Custom-domain takeover risk.** Without a verified domain, someone else
can claim `marjoriebagley.com` (or a subdomain) on GitHub Pages during any
window when DNS points at GitHub but the repo isn't serving it. *Fix:*
verify both `ianbeatty.com` and `marjoriebagley.com` under GitHub →
Settings → Pages → Verified domains, *before* changing DNS, and keep the
TXT records permanently. Never use wildcard DNS (`*.domain`) pointed at
GitHub.

**M3. Email spoofing of @marjoriebagley.com.** If the domain sends no mail
(per `_RedesignPlan.md`, no addresses are in use), say so in DNS so nobody
can phish "as" Marjorie: TXT `v=spf1 -all` on the apex and
`_dmarc` TXT `v=DMARC1; p=reject;`. If a forwarding alias is set up later
(Cloudflare Email Routing, ImprovMX), use that provider's SPF record
instead of `-all`.

**M4. Every concert link was broken (fixed in this PR; integrity, not
security).** Jekyll's built-in `url` on collection documents shadowed the
events' `url` field, so all 33 titles linked to nonexistent
`/events/….html` pages. The field is now `link`.

### Low (fixed in this PR unless noted)

- **CI permissions broader than needed.** Workflow-wide `pages: write` +
  `id-token: write` also reached the build job, which runs Ruby gems. Now
  per-job; only the deploy job can publish. The build checkout no longer
  persists a token.
- **No automated update notices.** Added `.github/dependabot.yml` for
  GitHub Actions. Gems need no Dependabot: with `Gemfile.lock` gitignored,
  every CI build, including the Monday cron, already takes the newest
  Jekyll 4.x. (bundler-audit on today's resolution: clean.)
- **No Content-Security-Policy.** Added a `<meta>` CSP (`script-src 'none'`,
  self-only resources). It enforces the zero-JS rule in the browser, so
  injected markup from a CMS save or a scraped blurb can't run script. GitHub
  Pages can't set real HTTP headers, so `frame-ancestors`/HSTS aren't
  available. **Side effect:** any future embed (e.g. a YouTube video) must be
  allowed in that tag or it will be silently blocked.
- **Scraper trusted remote input.** GSO data went unescaped into filenames,
  YAML and rendered Markdown. Now: non-GSO URLs abort loudly, slugs are
  sanitized, title/venue are YAML-quoted, and `<` and `{` in blurbs are
  neutralized.
- **Sveltia loaded as floating "latest".** Now `@^5`, Sveltia's own
  recommendation: security and minor releases still arrive automatically, but
  a breaking 6.0 can't. *Not done:* exact-version pin + Subresource Integrity.
  That would stop a malicious release, but it means manual bumps several
  times a week (Sveltia ships that often), or silently missing security
  fixes. H1's GitHub App is the better lever.
- **Actions referenced by major tag, not commit SHA (accepted).** SHA
  pinning defends against tag hijacking (the 2025 tj-actions incident), but
  it turns Dependabot into a monthly PR to merge. Every action here is
  GitHub-owned except `ruby/setup-ruby`. Revisit if Ian wants maximum
  hardening over minimum attention.
- **`main` unprotected (planned).** Anyone with push access, and every
  Sveltia save, deploys directly. Protecting `main` is already slated for
  the cutover (see `CLAUDE.md`).
- **`/mockups/` is publicly served** and loads Google Fonts. This only leaks
  visitor IPs to Google. Delete at launch, as already planned.

### Clean (checked, nothing to do)

- No secrets in git history (all branches, 50 commits; token/key/password
  patterns).
- Public site: no JavaScript (only JSON-LD data), no forms, no third-party
  resources; fonts are self-hosted.
- `sync-preview.yml` has `contents: write` but runs only on push to `main` or
  manual dispatch. It has no `pull_request_target` or other untrusted trigger.
- Liquid output of titles is escaped. Unescaped fields (series, venue,
  blurb) come only from trusted editors, and the CSP now backstops them.

## Ian's checklist (one-time, ~30 min)

- [ ] 2FA (passkey/TOTP) on GitHub, Cloudflare, DreamHost; recovery codes saved
- [ ] GitHub → Settings → Applications: revoke OAuth apps/tokens you don't use
- [ ] Repo → Settings → Security: enable **Dependabot alerts**, **secret
      scanning** and **push protection** (free for public repos)
- [ ] Repo → Settings → Actions → General: workflow permissions =
      "Read repository contents" (the workflows request what they need)
- [ ] Repo → Settings → Pages: "Enforce HTTPS" checked
- [ ] GitHub → Settings → Pages → Verified domains: `ianbeatty.com`
      (and `marjoriebagley.com` before cutover)
- [ ] DNS sanity: `dig +short TXT _github-pages-challenge-ibeatty.ianbeatty.com`
      returns the record; `dig +short random123.ianbeatty.com` returns
      nothing (no wildcard)
- [ ] Switch Sveltia auth to a GitHub App (H1)
- [ ] Old WordPress interim hygiene (H2), unless the cutover happens first

## Cutover readiness (DreamHost exit)

The site is technically ready to cut over now: everything uses
`relative_url`, and the old "root-absolute favicon" issue is already gone.
Page content waits on Marjorie. Do these in order (this supersedes the
shorter list in `_RedesignPlan.md`):

1. **Email first.** Re-confirm that nobody uses an @marjoriebagley.com
   address: check DreamHost Panel → Mail for mailboxes and forwards. If one
   is wanted later, set up Cloudflare Email Routing or ImprovMX *before*
   touching MX.
2. **Archive** anything wanted from the WordPress site (export, or download
   `wp-content/uploads`).
3. **Verify the domain on GitHub** (account → Pages → Verified domains →
   TXT `_github-pages-challenge-ibeatty`). Keep the TXT permanently.
4. **Repo edits** (one commit): `_config.yml` add
   `url: "https://marjoriebagley.com"` (canonical/OG tags; it's unset today).
   In `admin/config.yml`, set `site_url`/`display_url` to the new domain. Its
   `public_folder: /images/uploads` is root-absolute: it breaks CMS-uploaded
   images under `/marjoriebagley/` today but is correct after cutover.
5. **DNS at DreamHost:** apex A → 185.199.108.153, .109, .110, .111 (plus
   AAAA 2606:50c0:8000::153, …8001, …8002, …8003); `www` CNAME →
   `ibeatty.github.io`; the SPF/DMARC records from M3; MX per step 1.
   Re-check these values against GitHub's docs on the day.
6. **Repo → Settings → Pages → Custom domain** `marjoriebagley.com`. Wait for
   the certificate, then check **Enforce HTTPS**.
7. **Verify:** apex and www over https, the http→https redirect, `/admin/`
   sign-in (update `ALLOWED_DOMAINS` and the GitHub App/OAuth homepage URL),
   all four pages, concert links.
8. **Then** protect `main` (require PRs) and decide on Sveltia's branch, per
   `CLAUDE.md`. Delete `mockups/`.
9. **DreamHost:** delete the hosting plan, choosing "No Hosting / DNS only"
   so the registration and DNS survive. Optionally transfer the registration
   to Cloudflare later (cheaper, and DNS gets DNSSEC easily). Auto-renew on
   either way.
