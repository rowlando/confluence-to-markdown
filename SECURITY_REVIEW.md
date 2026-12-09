# Security review: Leaden Boot Virtual Walker

- **Target:** https://leaden-boot-virtual-walker.netlify.app/ (Netlify, static)
- **Date:** 9 December 2026
- **Scope:** passive only. I read the shipped code, fetched public URLs and inspected headers. No fuzzing, brute forcing, load or state-changing requests.
- **Method:** the working folder (`confluence-to-markdown`) is not the site's repo, so the review is of the **live build**. I fetched `index.html` (149 KB, one self-contained file) and its same-origin data files, and inspected the code. jsDelivr is blocked from my sandbox, so I took three.js 0.170.0 from the npm registry instead and audited that (see §6).

## Summary

1. **Overall risk: low.** The site is static, with no login, no PII, no forms, no functions and no API keys. I found **no DOM-XSS path**: every dynamic value reaches the DOM through `textContent`/`append`.
2. **The one real security gap:** three.js is loaded from jsDelivr without Subresource Integrity, and the site sends no CSP or anti-framing headers. A compromised CDN file could therefore run arbitrary code on the origin, for example to rewrite the safety and cut-off information. Self-host three.js and add the `_headers` block in §4.
3. **The main integrity issue is not code:** the pace planner checks finish times against 2022 cut-offs. One of them (CP6 Pilsbury, 18:50) looks less strict than the 2022 cut-off a mile earlier (Sheen Hill, 18:30), so the planner could show "spare" time a walker doesn't have.

## 1. Map of the app

| Item | Finding |
|---|---|
| Framework / bundler | None. One hand-written `index.html` with inline `<style>`, an inline `<script type="importmap">` (line 27), inline JSON data (`#infoData`, line 218) and one inline `<script type="module">` (line 428, ~96 KB). No build step is visible, and there is no `package.json` to inspect. |
| Third-party libraries | **three.js 0.170.0** (`three.module.min.js` + `examples/jsm/controls/OrbitControls.js`) from `cdn.jsdelivr.net`, via the import map. Nothing else. |
| Same-origin data | `data/meta.json`, `route.json`, `terrain.txt`, `trees.txt`, `lines.txt`, `buildings.json`, `tex/t_{c}_{r}.jpg`, `texhd/t_{c}_{r}.jpg`, `map2d.json`, `map2d.jpg`. All are fetched with relative URLs (lines 431–445, 605, 619, 1838–1839). |
| External origins loaded | `https://cdn.jsdelivr.net` (script), `https://fonts.googleapis.com` (CSS), `https://fonts.gstatic.com` (fonts). **No** tile servers, terrain APIs, analytics or trackers: lidar, OSM and Sentinel data are pre-baked and self-hosted. |
| Outbound links (all `https`, all `rel="noopener"`, none use `target="_blank"`) | facebook.com/groups/…, sientries.co.uk, leadenboot.org.uk, alstonefield.org, alstonefield-pc.gov.uk, plotaroute.com (map/2532071, map/2175963), doi.org, nationalarchives.gov.uk (OGL), openstreetmap.org/copyright, element84.com, threejs.org |
| Other | A Netlify marketing HTML comment (lines 5–7) and a `claude:search` meta tag. Both are harmless. |

## 2. Findings

Severity is rated for a static, no-login, no-PII site.

| ID | Severity | Status | Finding | Evidence | Fix |
|---|---|---|---|---|---|
| SR-01 | **Medium** | Verified | Third-party script loaded with no SRI. A jsDelivr or npm compromise would run arbitrary JS on the origin. That could rewrite cut-off and safety text, inject phishing, or redirect users. The version **is** pinned exactly (`@0.170.0`), which limits the risk but does not remove it. | `index.html:27` `{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js","three/addons/":"https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"}}`. No `integrity` anywhere in the page. | Self-host both files (preferred), or add import-map `integrity` (§3). |
| SR-02 | **Medium** (data integrity) | Suspected | The planner's CP6 cut-off may be less strict than the real one. CP6 Pilsbury uses `close: '18:50'`, but its own note says that in 2022 Sheen Hill, about a mile **before** it, closed at 18:30. Someone planning against 18:50 can be shown "15 min spare" and still miss the earlier cut. | `index.html:1483`; margin computed at ~line 1530 (`hm(info.close) - t`). **To confirm:** check the organisers' 2022 final instructions to see where 18:50 comes from, and whether a Sheen Hill cut-off applies in 2027. | Use the strictest known cut-off on that stretch, or add a Sheen Hill row (§3). |
| SR-03 | Low | Verified | No Content-Security-Policy. There are no injection sinks today (see SR-09), so in practice this is defence in depth. Its value here is to limit the damage from SR-01 and from future edits. | `curl -sI /` returns only `cache-control`, `content-type`, `etag`, `server`, `strict-transport-security`, `vary`, `age`, `cache-status`, `x-nf-request-id`. | `_headers` CSP (§4). |
| SR-04 | Low | Verified | The page can be framed (no `frame-ancestors` and no `X-Frame-Options`). There are no state-changing actions, so classic clickjacking gains nothing. The realistic abuse is a look-alike page that frames the guide under misleading surrounding text. | Same header dump. | `frame-ancestors 'none'` + `X-Frame-Options: DENY`. |
| SR-05 | Low | Verified | Several hardening headers are missing: `X-Content-Type-Options`, `Referrer-Policy`, `Permissions-Policy`, `Cross-Origin-Opener-Policy`, `Cross-Origin-Resource-Policy`. The practical impact is small. Content types are already correct (`application/json`, `image/jpeg`). Browsers already default to `strict-origin-when-cross-origin`. The page requests no powerful features (no geolocation, camera or fullscreen calls found). | `curl -sI` on `/`, `/data/meta.json` and `/data/map2d.jpg`. | `_headers` (§4). |
| SR-06 | Low | Verified | CP5 Hulme End shows "not published" in the planner with no indication of risk, even though the code knows Ecton (mile 15.6) closed at 16:30 in 2022. | `index.html:1482`; the planner renders `'not published'` when `close` is null. | Show "≈16:30 (Ecton, 2022)" in grey, or flag the row. |
| SR-07 | Low | Verified | The planner's cut-offs are 2022 values shown in a 2027 planner. The page does say so, in the footnote under the table (line 361) and in "(2022 time)" on the checkpoint cards, but the green/amber/red "spare" badges read as authoritative. | `index.html:361`, `1530–1533`, facilities `add('Closes', … '(2022 time)')`. | Rename the column header to "Closed in 2022*". Add "(2022)" to each badge, e.g. "1 h 05 spare vs 2022". |
| SR-08 | Low (privacy) | Verified | Google Fonts are loaded from Google, so every visitor's IP address goes to Google. This is a UK/EU GDPR consideration (e.g. LG München 2022), not an exploit. | `index.html` lines 24–25. | Self-host Barlow/Barlow Condensed (OFL licence) and drop both origins from the CSP. |
| SR-09 | Info | Verified | **No DOM XSS.** Every source traced to its sinks:<br>• **Finish-time input** `#planFinish` → `hm()` → numbers → `textContent` (lines 1514–1534).<br>• **localStorage** `lb-fly` → `state.view`, `state.speed`, `cfg.wx`, `cfg.start`, `cfg.dur`. These are used as lookup keys, numbers and string comparisons only. `lb-tips` and `lb-compact` are compared to `'0'` or `'1'`.<br>• **Fetched JSON** (`route.json`, `map2d.json`, `meta.json`) and **`#infoData`** → `JSON.parse` → `textContent` / `createElement` / `setAttribute` on SVG.<br>• **URL hash/query:** never read (no `location.*` or `URLSearchParams`).<br>The only `innerHTML` uses are constant strings (lines 1060 and 1173). No `eval`, `new Function`, string `setTimeout`, `document.write`, `insertAdjacentHTML` or `postMessage` handlers. The `meta.json` tile template is always prefixed with `data/` (line 605), so it stays same-origin. | grep over `index.html`; lines cited. | None needed. |
| SR-10 | Info | Verified | Robustness: a corrupted `lb-fly.wx` value in localStorage (e.g. `"xyz"`) makes `WX[cfg.wx]` undefined, so every frame throws at `W_.snow` and the 3D view freezes until storage is cleared. Only the user or the site's own code can write that storage, so this is a self-inflicted fault, not an attack. | `index.html:1207` (no check against the allowed keys), `1359`, `1398`. | `if (WX[sv.wx]) cfg.wx = sv.wx;` (same for `view` and `speed`). |
| SR-11 | Info | Verified | Out-of-range finish times are clamped silently: anything outside 12:30–21:00 becomes 12:30 or 21:00 without a message. | `index.html:1515` `clamp(fin - 540, 210, 720)`. | Show "Finish closes at 21:00" when clamped. |
| SR-12 | Info | Suspected | The distance figures disagree slightly. The About text says the GPX measures 26.7 mi, but `route.json` summary says `distance_mi: 26.5` (42 650 m), and the toilet table puts the finish at 26.6. **To confirm:** compare against `TOTAL` as computed at runtime. | `/data/route.json` summary; About section (line ~412). | Derive the text from `TOTAL`. |
| SR-13 | Info | Verified | No secrets in the shipped code. Searched for Mapbox `pk.ey…`, Google `AIza…`, `api_key`, `token`, `secret`, MapTiler, Cesium and Sentry: none found. All map data is self-hosted, so the site needs no keys and has no quota exposure. | grep over `index.html` and `meta.json`. | None. |
| SR-14 | Info | Verified | No source maps or debug code found. `index.html.map` returns 404. The npm copy of three 0.170.0 has no `sourceMappingURL` in either file. There are no `console.log`/`debugger` statements, only 2 `console.warn` calls in texture-load error handlers. | `curl` returns 404; grep. | None. |
| SR-15 | Info | Verified | Outbound links are clean: no `target="_blank"` and no `http://` links or downloads. The GPX "downloads" are links to plotaroute.com pages over `https`. | grep: 0 `target="_blank"`, 0 non-W3C `http://`. | None. |
| SR-16 | Info | Verified | `robots.txt` and `/.well-known/security.txt` are missing (both return 404). | `curl -w '%{http_code}'`. | Optional (§3). |
| SR-17 | Info | Verified | Netlify surface: no forms (`<form>`/`data-netlify` = 0), `/.netlify/functions/` returns 404, unknown paths return a 404 page (no catch-all redirect seen), and `deploy-preview-1--…` and `main--…` both return 404. | `curl` status codes. | See "Couldn't check". |
| SR-18 | Info | Verified | Dependencies: `npm audit` on `three@0.170.0` found **0 vulnerabilities**. The latest release is 0.187.0; upgrading is optional and is not a security fix. There are no build-time dependencies to audit (no `package.json`). | `npm audit` in scratch project. | Optional upgrade. |
| SR-19 | Info | Verified | Data files are cached for `max-age=86400` under unversioned names, so a corrected `route.json` can be up to 24 h stale for returning visitors. The cut-off times are inline in the HTML, which uses `must-revalidate`, so safety text updates immediately. | `curl -sI /data/meta.json`. | Version file names when data changes, if this matters. |

HSTS is already good: `max-age=31536000; includeSubDomains; preload` on every response.

## 3. Exact fixes for the Medium findings

### SR-01: self-host three.js (preferred)

Download the two files once, from the npm tarball or jsDelivr, and commit them:

```
vendor/three@0.170.0/three.module.min.js            # from build/three.module.min.js
vendor/three@0.170.0/addons/controls/OrbitControls.js  # from examples/jsm/controls/OrbitControls.js
```

`OrbitControls.js` only imports `'three'`, so the import map still resolves it.

```diff
-<script type="importmap">{"imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js","three/addons/":"https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"}}</script>
+<script type="importmap">{"imports":{"three":"/vendor/three@0.170.0/three.module.min.js","three/addons/":"/vendor/three@0.170.0/addons/"}}</script>
```

Then drop `https://cdn.jsdelivr.net` from the CSP below. The files are about 700 KB; Netlify's CDN serves them as fast as jsDelivr does.

### SR-01, alternative: keep jsDelivr and add import-map integrity

This works in Chrome/Edge 127+, Safari 18+ and Firefox 138+. Older browsers ignore it, which is the same as today.

```html
<script type="importmap">{
 "imports":{"three":"https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js",
            "three/addons/":"https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/"},
 "integrity":{
  "https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js":"sha384-IDC7sAMAIMB/TZ6dgKKPPAKZ2bXXXP8+FBMBC8cU319eBhKITx+PaalhfDkDNH28",
  "https://cdn.jsdelivr.net/npm/three@0.170.0/examples/jsm/controls/OrbitControls.js":"sha384-aJoe4qqS/DgF2jh9njAuvA6QIveJYoCuYOfYjdFY8P3eawzmc9bEQ40jq2TvOyuP"}
}</script>
```

These hashes are from the **npm tarball** of three@0.170.0. jsDelivr was blocked from my sandbox, so verify them against the CDN before shipping:

```sh
curl -s https://cdn.jsdelivr.net/npm/three@0.170.0/build/three.module.min.js | openssl dgst -sha384 -binary | openssl base64 -A
```

Changing the import map changes its CSP hash (§4).

### SR-02: CP6 cut-off

If the 2022 instructions confirm the 18:30 Sheen Hill cut-off, plan against the stricter time:

```diff
-  CP6: { where: 'Pilsbury', close: '18:50', note: 'In 2022 Pilsbury was unmanned (you beep in with your wristband) and Sheen Hill, about a mile before it, closed at 18:30.', toilets: '' },
+  CP6: { where: 'Pilsbury', close: '18:30', note: 'Planned against the 2022 Sheen Hill cut-off (18:30), about a mile before Pilsbury. In 2022 Pilsbury itself was unmanned.', toilets: '' },
```

For CP5 (SR-06), apply the same idea: `close: '16:30', note: 'Ecton (mile 15.6) closed at 16:30 in 2022; Hulme End was not on the list.'`.

## 4. Recommended `_headers`

Every origin below is one I actually found. Inline items covered:

- **Inline scripts:** the import map (`sha256-LMRQ…`) and the module (`sha256-6ucE…`). `#infoData` is `application/json`, which is not executed, so CSP doesn't need it.
- **Styles:** 8 `<style>` blocks, 19 `style=""` attributes and one `data:` SVG background (line 124). I've allowed `'unsafe-inline'` for styles only: style injection is low-risk here, and hashing 19 attributes is brittle.
- **Images:** the `blob:` image at line 1840.
- **Fetches:** all same-origin.

**The script hashes change every time you edit the import map or the inline module.** Recompute them before each deploy (snippet at the end of this section). Better still, move the module into `/app.js` so that `'self'` covers it and only the import-map hash remains.

### Step 1: Report-Only (deploy, use every feature, watch the browser console for `[Report Only]` violations)

```
/*
  Content-Security-Policy-Report-Only: default-src 'none'; script-src 'self' 'sha256-LMRQHBdmpsf967ulA3yK5RgCPvlK95SIl24M+V9wplg=' 'sha256-6ucE3ot1TGSe2HL5kl9ENStP1EWqyILeZ5PfxncY/jo=' https://cdn.jsdelivr.net; style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; font-src https://fonts.gstatic.com; img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; upgrade-insecure-requests
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), browsing-topics=()
  Cross-Origin-Opener-Policy: same-origin

/data/*
  Cross-Origin-Resource-Policy: same-origin
```

There is no reporting backend, so the violations only show in DevTools. That is enough for a single-page site. If you want them collected, add `report-uri <endpoint>` for a free collector.

### Step 2: enforce (after a clean Report-Only run; shown after self-hosting three.js and fonts)

```
/*
  Content-Security-Policy: default-src 'none'; script-src 'self' 'sha256-<import-map hash>'; style-src 'self' 'unsafe-inline'; font-src 'self'; img-src 'self' data: blob:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'; object-src 'none'; upgrade-insecure-requests
  X-Frame-Options: DENY
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), serial=(), bluetooth=(), browsing-topics=()
  Cross-Origin-Opener-Policy: same-origin

/data/*
  Cross-Origin-Resource-Policy: same-origin
```

If you keep jsDelivr and Google Fonts, enforce the Step 1 policy with `-Report-Only` removed. Don't add COEP: it would break cross-origin fonts and the CDN, and the site doesn't need cross-origin isolation.

To recompute the hashes:

```sh
python3 - index.html <<'EOF'
import re,hashlib,base64,sys
h=open(sys.argv[1],encoding='utf-8').read()
for a,b in re.findall(r'<script([^>]*)>(.*?)</script>',h,re.S):
    if 'application/json' in a: continue
    print(a.strip(), "'sha256-"+base64.b64encode(hashlib.sha256(b.encode()).digest()).decode()+"'")
EOF
```

### Optional low-priority files

```
# robots.txt
User-agent: *
Allow: /
```

```
# .well-known/security.txt
Contact: mailto:<your address>
Expires: 2027-12-31T00:00:00Z
Preferred-Languages: en
```

## 5. Couldn't check, and why

- **`netlify.toml`, `_headers`, `_redirects`, build settings:** not in this folder. The working directory is an unrelated repo (`confluence-to-markdown`), and these files aren't served publicly. I could only infer behaviour: unknown paths return 404 and there are no visible redirects. Open redirects in `_redirects` can only be ruled out by reading the file.
- **Deploy previews and branch deploys:** I tried `deploy-preview-1--…` and `main--…` (both 404), but I can't list your deploys without Netlify access. Check Site settings → Build & deploy → Deploy contexts, and whether "Password protect / Visitor access" covers non-production deploys.
- **jsDelivr directly:** blocked by this sandbox's network policy. The SRI hashes and the "no source map" check come from the npm tarball of the same version, which jsDelivr mirrors byte-for-byte for files in the package. Verify with the `curl` command in §3.
- **Data accuracy against the source documents:** the organisers' 2022 final instructions aren't public to me, so SR-02, SR-06 and SR-12 stay *Suspected* until you compare them.
- **Runtime behaviour in a browser:** this was a static read of the code. I didn't run the page, so the CSP has not been tested live. That's what the Report-Only step is for.
- **Third-party link targets** (Facebook, SiEntries, plotaroute): out of scope and not checked beyond confirming they use `https`.
