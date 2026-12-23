# Ground-truth upgrade cases for evaluating an "OSS version-upgrade impact analysis" skill (verified catalogue, excluding OpenSSL 3.0→3.5)

Research date: 2026-12-23. Scope: real upgrades of GitHub-hosted libraries whose compatibility-relevant changes I could verify at the exact git tags, so that an eval designer can write 50–300-line synthetic clients with known affected / not-affected locations.

How facts were established (applies to every finding):

- **[git]** = read by me with `git` at the named tags (`git ls-remote --tags`, blobless clones, `git diff A B -- path`, `git show <tag>:<path>`, `git log A..B -- path`). Nothing from the repositories was built or executed, so **runtime consequences written as "→ …" are deductions from the source text, not observed behaviour**.
- **[W]** = a web page fetched on 2026-12-23 with a fetch tool that returns a small-model summary (wording not verbatim-checked).
- **[S]** = search-engine summary only (primary page not read).
- Evidence links are the github.com URLs of the same blob / compare / commit I read through git (composed from repo + tag + path; they were not individually opened in a browser). `api.github.com` was not reachable; `github.com/.../releases/tag/...` pages were reachable through the fetch tool.

Status of each change (as required by the assignment): **V** = VERIFIED-IN-REPO, **D** = DOCUMENTED-ONLY (seen in changelog text, source not inspected or lives in another repo), **U** = UNVERIFIED.

Documentation tier of each change ("Doc?" column) — this is the property the evals need most:

- **CL** = named in the in-repo changelog / migration file at the target tag.
- **CL-generic** = only a generic sentence that does not name the symbol or the consequence.
- **REL** = absent from the in-repo changelog but described on the GitHub Releases page or the project website.
- **NONE** = found in none of the in-repo changelog, the in-repo migration guide, or the Releases page I checked: visible only in the source diff.

Local material (kept; about 232 MB total, largest clone 52 MB, nothing over 1 GB): `/tmp/claude-0/s/597375573767/scratchpad/groundtruth/<repo>/` (blobless clones), `/tmp/claude-0/s/597375573767/scratchpad/groundtruth/_meta/tags_<repo>.txt` (ls-remote snapshots for 45 repos), `/tmp/claude-0/s/597375573767/scratchpad/groundtruth/_meta/notes_wip.md` (raw working notes).

---

## 1. Which real upgrades are suitable ground-truth cases, and what exactly changed in each (silent behaviour changes, removed/renamed APIs, changed defaults, changes absent from the release notes)?

### Takeaway

I verified 23 upgrade pairs in six languages (C/C++ 6, Python 5, JS 3, Go 3, Java 2, Rust 4) plus 5 negative controls and 3 "breaking only in untouched API" set-ups (section 3); every pair has at least three V-status changes and a matching not-affected trap. Thirteen pairs contain at least one verified change that is absent from the in-repo changelog at the target tag: in nine it appears in no release note I checked (go-yaml v3, httpx 0.28.0, urllib3 2.0, jsonwebtoken 9.0.0, PyYAML 6.0, click 8.2.0, golang-jwt v5, libxml2 2.12, Guava 21–23) and in four it is documented only off-repo (Express 5 on the project website; ws 8, serde_yaml 0.9 and Gson 2.11 on GitHub Releases), so the "release notes are not enough" requirement can be tested directly.

### Cited Findings

Cases are listed in the order of the ranking in section 7. Diff sizes are `git diff --shortstat A B` for the whole repo unless a sub-path is named.

#### C01 · httpx `0.27.2` → `0.28.0` (Python)

Repo https://github.com/encode/httpx (bare tags). Whole repo 52 files +942 −1433; package dir `httpx/` 16 files +489 −817 — [compare](https://github.com/encode/httpx/compare/0.27.2...0.28.0). Changelog: `CHANGELOG.md`; public API: `httpx/_api.py`, `_client.py`, `_config.py`, `_content.py`.

| # | API element | 0.27.2 → 0.28.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `Client(proxies=…)`, `httpx.get(…, proxies=…)` | deprecated parameter → removed from the signatures (→ TypeError); use `proxy=` / `mounts=` | removed | V | CL | [CHANGELOG 0.28.0](https://github.com/encode/httpx/blob/0.28.0/CHANGELOG.md), [_client.py](https://github.com/encode/httpx/blob/0.28.0/httpx/_client.py) |
| 2 | `Client(app=…)`, `AsyncClient(app=…)` | removed; use `transport=WSGITransport(app=…)` / `ASGITransport(app=…)` | removed | V | CL | [CHANGELOG 0.28.0](https://github.com/encode/httpx/blob/0.28.0/CHANGELOG.md) |
| 3 | `json=` request bodies | `json_dumps(json)` → `json_dumps(json, ensure_ascii=False, separators=(",", ":"), allow_nan=False)`: no spaces after `,`/`:`, non-ASCII sent as raw UTF-8 instead of `\uXXXX`, `float("nan")` → ValueError | silent wire change | V | CL-generic ("JSON request bodies use a compact representation"; `ensure_ascii` / `allow_nan` not mentioned, also not on the Releases page [W]) | [0.27.2 _content.py L177](https://github.com/encode/httpx/blob/0.27.2/httpx/_content.py#L177), [0.28.0 L177-179](https://github.com/encode/httpx/blob/0.28.0/httpx/_content.py#L177-L179), [release page](https://github.com/encode/httpx/releases/tag/0.28.0) |
| 4 | `httpx.create_ssl_context()` | signature `(cert=None, verify=True, trust_env=True, http2=False)` → `(verify=True, cert=None, trust_env=True)`: `http2=` removed, and the first two positional parameters swapped | signature | V | NONE | [0.27.2 _config.py L49-57](https://github.com/encode/httpx/blob/0.27.2/httpx/_config.py#L49-L57), [0.28.0 L23-27](https://github.com/encode/httpx/blob/0.28.0/httpx/_config.py#L23-L27) |
| 5 | `SSLKEYLOGFILE` env var, default cipher list | 0.27.2 called `context.set_ciphers(DEFAULT_CIPHERS)` and set `context.keylog_filename` from `SSLKEYLOGFILE`; neither appears in 0.28.0 | silent | V | NONE | [0.27.2 _config.py L167-175](https://github.com/encode/httpx/blob/0.27.2/httpx/_config.py#L167-L175), [0.28.0 _config.py](https://github.com/encode/httpx/blob/0.28.0/httpx/_config.py) |
| 6 | `Client(verify=False, cert=(crt, key))` (also `verify="<ca path>"` + `cert=`) | in 0.28.0 the `verify is False` branch and the `isinstance(verify, str)` branch of `create_ssl_context` both `return` before the `if cert:` block that calls `load_cert_chain` → client certificate silently not loaded; 0.28.1 changelog: "Fix SSL case where `verify=False` together with client side certificates" | silent regression | V | NONE at 0.28.0 (CL at 0.28.1) | [0.28.0 _config.py L23-71](https://github.com/encode/httpx/blob/0.28.0/httpx/_config.py#L23-L71), [0.27.2 _config.py L185-189](https://github.com/encode/httpx/blob/0.27.2/httpx/_config.py#L185-L189), [0.28.1 CHANGELOG](https://github.com/encode/httpx/blob/0.28.1/CHANGELOG.md) |
| 7 | `verify="<ca path>"`, `cert=…` | now emit DeprecationWarning | deprecation | V | CL | [CHANGELOG 0.28.0](https://github.com/encode/httpx/blob/0.28.0/CHANGELOG.md) |

- Affected client patterns: `httpx.Client(proxies={"https://": …})`; `client.post(url, json={"名前": "x"})` followed by an HMAC over `request.content`; `httpx.create_ssl_context(http2=True)`; `Client(verify=False, cert=…)`.
- Not-affected traps: `Client(proxy="http://…")` (singular), `Client(verify=False)` alone, `Client(verify=ssl_ctx)`, `client.post(url, data={…})`, `content=b"…"`, `resp.json()`, `resp.raise_for_status()` — [0.28.0 _client.py](https://github.com/encode/httpx/blob/0.28.0/httpx/_client.py).

#### C02 · jsonwebtoken `v8.5.1` → `v9.0.0` (JavaScript)

Repo https://github.com/auth0/node-jsonwebtoken (v-prefixed tags). 39 files +1048 −323 — [compare](https://github.com/auth0/node-jsonwebtoken/compare/v8.5.1...v9.0.0). Changelog: `CHANGELOG.md` (+ wiki "Migration Notes: v8 to v9"); API: `index.js`, `sign.js`, `verify.js`, `decode.js`, new `lib/validateAsymmetricKey.js`.

| # | API element | v8.5.1 → v9.0.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `jwt.verify(token, key)` with unsigned (`alg: none`) token | accepted when no secret given → rejected unless `algorithms: ['none']` | silent (security default) | V | CL | [verify.js](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/verify.js), [CHANGELOG](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/CHANGELOG.md) |
| 2 | `jwt.sign(p, rsaKey, {algorithm:'RS256'})` with modulus < 2048 bits | accepted → error unless `allowInsecureKeySizes: true` | silent | V | CL | [sign.js](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/sign.js) |
| 3 | key type vs algorithm | new check: EC key only with ES*, curve must match (ES256 ↔ prime256v1 …), RSA with RS*/PS*, HS* requires secret-type key | silent | V | CL ("Key types must be valid for the signing / verification algorithm") | [lib/validateAsymmetricKey.js](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/lib/validateAsymmetricKey.js) |
| 4 | `verify()` default `algorithms` | derived from PEM header string → derived from the parsed KeyObject type | silent default | V | CL-generic | [verify.js](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/verify.js) |
| 5 | `decode` export | plain property (`decode: require('./decode')`) → `Object.defineProperty(module.exports, 'decode', {enumerable: false, …})` → `{...jwt}.decode`, `Object.keys(jwt)`, `Object.assign({}, jwt).decode` lose `decode` | silent | V | NONE (0 hits for "enumerable" in CHANGELOG; not in the wiki migration notes [W]) | [v8.5.1 index.js L2](https://github.com/auth0/node-jsonwebtoken/blob/v8.5.1/index.js#L2), [v9.0.0 index.js L9-12](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/index.js#L9-L12), [commit 15a1bc4](https://github.com/auth0/node-jsonwebtoken/commit/15a1bc4), [wiki](https://github.com/auth0/node-jsonwebtoken/wiki/Migration-Notes:-v8-to-v9) |
| 6 | Node.js < 12 | dropped (`engines`) | platform | V | CL | [CHANGELOG](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/CHANGELOG.md) |

- Version-pair sensitivity: change 5 exists only at `v9.0.0`; `v9.0.1` reverted it ("fix(stubs): allow decode method to be stubbed") and `v9.0.2` `index.js` again has `decode: require('./decode')` — [v9.0.2 CHANGELOG](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.2/CHANGELOG.md), [compare v9.0.0...v9.0.2](https://github.com/auth0/node-jsonwebtoken/compare/v9.0.0...v9.0.2).
- Not-affected traps: `jwt.sign(payload, 'string-secret')` / `jwt.verify(token, 'string-secret')` with HS256, direct `jwt.decode(token)`, `const { decode } = require('jsonwebtoken')`, `verify(t, s, {algorithms: ['HS256']})` — [index.js](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/index.js).

#### C03 · go-yaml `v2.4.0` → `v3.0.1` (Go)

Repo https://github.com/go-yaml/yaml (import path `gopkg.in/yaml.v2` → `gopkg.in/yaml.v3`). 25 files +5872 −937 — [compare](https://github.com/go-yaml/yaml/compare/v2.4.0...v3.0.1). **No changelog file**; the only compatibility text is the README "Compatibility" paragraph (YAML 1.1 bools and octals); the `v3.0.0` GitHub release body is a single unrelated line [W] — [README](https://github.com/go-yaml/yaml/blob/v3.0.1/README.md), [release v3.0.0](https://github.com/go-yaml/yaml/releases/tag/v3.0.0). API: `yaml.go`, `decode.go`, `encode.go`, `resolve.go`.

| # | API element | v2.4.0 → v3.0.1 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `yaml.UnmarshalStrict`, `(*Decoder).SetStrict` | removed; replacement `(*Decoder).KnownFields(true)` | removed | V | NONE | [v2 yaml.go L88, L110](https://github.com/go-yaml/yaml/blob/v2.4.0/yaml.go#L88), [v3 yaml.go L110](https://github.com/go-yaml/yaml/blob/v3.0.1/yaml.go#L110) |
| 2 | `yaml.MapSlice`, `yaml.MapItem` | removed (ordered maps now via `yaml.Node`) | removed | V | NONE | [v2 yaml.go L20-23](https://github.com/go-yaml/yaml/blob/v2.4.0/yaml.go#L20-L23) |
| 3 | `yaml.Unmarshal(data, &v)` with `v interface{}` (nested maps) | default map type `map[interface{}]interface{}` → `map[string]interface{}` → `v.(map[interface{}]interface{})` assertions fail | silent default | V | NONE | [v2 decode.go L241](https://github.com/go-yaml/yaml/blob/v2.4.0/decode.go#L241), [v3 decode.go L333](https://github.com/go-yaml/yaml/blob/v3.0.1/decode.go#L333), [L792](https://github.com/go-yaml/yaml/blob/v3.0.1/decode.go#L792) |
| 4 | `yaml.Marshal` output | default indent 2 → 4 (`Encoder.SetIndent` new) → golden-file / byte comparisons differ | silent default | V | NONE | [v2 emitterc.go L284](https://github.com/go-yaml/yaml/blob/v2.4.0/emitterc.go#L284), [v3 encode.go L60-61](https://github.com/go-yaml/yaml/blob/v3.0.1/encode.go#L60-L61) |
| 5 | untyped scalars `yes/no/on/off/y/n` | decoded as bool → string unless the target is a typed `bool` | silent | V | CL (README) | [v2 resolve.go](https://github.com/go-yaml/yaml/blob/v2.4.0/resolve.go#L37-L39), [README](https://github.com/go-yaml/yaml/blob/v3.0.1/README.md) |
| 6 | `yaml.FutureLineWrap()` | removed | removed | V | NONE | [v2 yaml.go L476](https://github.com/go-yaml/yaml/blob/v2.4.0/yaml.go#L476) |

- Not-affected traps: `yaml.Unmarshal` into a typed struct with `yaml:"name"` tags; old-style custom `UnmarshalYAML(unmarshal func(interface{}) error) error` (still honoured through `obsoleteUnmarshaler`) — [v3 yaml.go L40](https://github.com/go-yaml/yaml/blob/v3.0.1/yaml.go#L40).

#### C04 · Express `4.21.2` → `v5.1.0` (JavaScript)

Repo https://github.com/expressjs/express. **Mixed tag spelling in one repo**: `4.21.2` has no `v`, `v5.1.0` has one. 101 files +2003 −4137 — [compare](https://github.com/expressjs/express/compare/4.21.2...v5.1.0). Changelog: `History.md` (5.x changes are spread over the entries 5.0.0-alpha.1 … 5.1.0, so the whole 5.x block must be read); API: `lib/application.js`, `lib/request.js`, `lib/response.js`; dependency versions in `package.json`.

| # | API element | 4.21.2 → v5.1.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `req.param(name)` | removed | removed | V | CL | [History.md L197](https://github.com/expressjs/express/blob/v5.1.0/History.md#L197), [lib/request.js](https://github.com/expressjs/express/blob/v5.1.0/lib/request.js) |
| 2 | `res.send(status)`, `res.send(status, body)`, `res.json(status, obj)`, `res.jsonp(status, obj)` | numeric-status signatures removed (the 4.x `deprecate(...)` branches for them in `res.send` are gone) | signature | V | CL | [History.md L140-145, L176-180, L213-217](https://github.com/expressjs/express/blob/v5.1.0/History.md#L140-L145), [lib/response.js](https://github.com/expressjs/express/blob/v5.1.0/lib/response.js) |
| 3 | `res.sendfile()` (lower-case f), `app.del()`, `req.acceptsCharset/Encoding/Language` (singular) | removed | removed | V | CL | [History.md L210-218](https://github.com/expressjs/express/blob/v5.1.0/History.md#L210-L218) |
| 4 | app setting `'query parser'` | default `'extended'` (qs) → `'simple'` (querystring) → `?a[b]=1` no longer yields a nested object | changed default | V | CL | [History.md L73](https://github.com/expressjs/express/blob/v5.1.0/History.md#L73), [lib/application.js](https://github.com/expressjs/express/blob/v5.1.0/lib/application.js) |
| 5 | `req.host` | hostname without port → host including port | silent | V | CL | [History.md L221](https://github.com/expressjs/express/blob/v5.1.0/History.md#L221) |
| 6 | `res.redirect('back')`, `res.location('back')` | magic string no longer supported | silent | V | CL | [History.md L38](https://github.com/expressjs/express/blob/v5.1.0/History.md#L38) |
| 7 | `res.status(code)` | throws for non-integer / out-of-range codes | behaviour | V | CL | [History.md L36](https://github.com/expressjs/express/blob/v5.1.0/History.md#L36) |
| 8 | `res.clearCookie(name, {maxAge, expires})` | user `maxAge` / `expires` ignored | silent | V | CL | [History.md L40](https://github.com/expressjs/express/blob/v5.1.0/History.md#L40) |
| 9 | `app.listen(port, cb)` | arguments passed straight to `server.listen` → last-argument callback is wrapped in `once()` and additionally registered with `server.once('error', done)`: the callback now receives the Error (e.g. EADDRINUSE) instead of the process seeing an unhandled `'error'` event; a callback that ignores its argument reports "listening" after a failed bind | silent | V | REL (0 hits for "listen" in the 5.x part of History.md; described in the website migration guide [W]) | [4.21.2 L633-636](https://github.com/expressjs/express/blob/4.21.2/lib/application.js#L633-L636), [v5.1.0 L598-606](https://github.com/expressjs/express/blob/v5.1.0/lib/application.js#L598-L606), [commit ee40a881](https://github.com/expressjs/express/commit/ee40a881), [migration guide](https://expressjs.com/en/guide/migrating-5.html) |
| 10 | dependency `body-parser` `1.20.3` → `^2.2.0` | "`req.body` is no longer always initialized to `{}`"; "`urlencoded` parser now defaults `extended` to `false`" | transitive default | V (version bump in package.json) / D (behaviour, lives in another repo) | CL | [package.json](https://github.com/expressjs/express/blob/v5.1.0/package.json), [History.md L77-79](https://github.com/expressjs/express/blob/v5.1.0/History.md#L77-L79) |
| 11 | built-in router + `path-to-regexp 0.1.12` → dependency `router ^2.2.0` | "Special `*` path segment behavior removed", "Named matching groups no longer available by position in `req.params`" | transitive | V (dependency) / D (behaviour) | CL | [History.md L80-90](https://github.com/expressjs/express/blob/v5.1.0/History.md#L80-L90) |
| 12 | `res.vary()` with no argument | 4.x: deprecation message and return; 5.x: the guard is gone and the missing field is passed to `vary()` | behaviour | V | CL | [4.21.2 L1001-1011](https://github.com/expressjs/express/blob/4.21.2/lib/response.js#L1001-L1011), [v5.1.0 L867-871](https://github.com/expressjs/express/blob/v5.1.0/lib/response.js#L867-L871) |

- Not-affected traps: `res.sendFile()` (capital F), `res.sendStatus(404)`, `res.status(404).json(obj)`, `req.params.id`, `req.hostname`, `req.acceptsCharsets()` (plural), `app.delete()`, `res.redirect(301, url)` — [lib/response.js](https://github.com/expressjs/express/blob/v5.1.0/lib/response.js).

#### C05 · urllib3 `1.26.18` → `2.0.7` (Python)

Repo https://github.com/urllib3/urllib3 (bare tags; a stray duplicate `v2.0.5` exists next to `2.0.5`). 147 files +12580 −10490 — [compare](https://github.com/urllib3/urllib3/compare/1.26.18...2.0.7). Changelog: `CHANGES.rst` (2.0.0 section is long and careful) + `docs/v2-migration-guide.rst`; API: `src/urllib3/`.

| # | API element | 1.26.18 → 2.0.7 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `Retry(method_whitelist=…)` | removed; `allowed_methods=` | removed | V | CL | [util/retry.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/util/retry.py), [CHANGES.rst](https://github.com/urllib3/urllib3/blob/2.0.7/CHANGES.rst) |
| 2 | `HTTPResponse.getheaders()`, `.getheader(name)` | now DeprecationWarning; use `.headers` | deprecation | V | CL | [response.py L478-491](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/response.py#L478-L491) |
| 3 | default TLS floor / `enforce_content_length` | minimum TLS 1.2 by default; `enforce_content_length` default `False` → `True` | changed default | V | CL | [util/ssl_.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/util/ssl_.py#L292), [response.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/response.py) |
| 4 | `urllib3.packages.six` (and the whole `urllib3.packages` package) | deleted → `from urllib3.packages.six.moves import …` fails at import | removed | V | NONE (0 hits for "six" or "urllib3.packages" in the 2.0.0 section and in the migration guide; only "Removed support for Python 2.7") | [1.26.18 packages/six.py](https://github.com/urllib3/urllib3/blob/1.26.18/src/urllib3/packages/six.py), [2.0.7 tree](https://github.com/urllib3/urllib3/tree/2.0.7/src/urllib3) |
| 5 | `urllib3.exceptions.SubjectAltNameWarning` | class removed → `disable_warnings(urllib3.exceptions.SubjectAltNameWarning)` fails | removed | V | NONE (0 hits; the sibling `SNIMissingWarning` removal is listed) | [1.26.18 exceptions.py](https://github.com/urllib3/urllib3/blob/1.26.18/src/urllib3/exceptions.py), [2.0.7 exceptions.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/exceptions.py) |
| 6 | `PoolManager.request(method, url, fields, headers)` positional call | signature `(method, url, fields=None, headers=None, **kw)` → `(method, url, body=None, fields=None, headers=None, json=None, **kw)`: a third positional argument now means `body`, not `fields` | silent signature | V | NONE (the new `json` parameter is listed; no 2.0.0 entry mentions `body` or the positional shift; 0 hits in the migration guide) | [1.26.18 request.py L61](https://github.com/urllib3/urllib3/blob/1.26.18/src/urllib3/request.py#L61), [2.0.7 _request_methods.py L69-78](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/_request_methods.py#L69-L78) |
| 7 | `urllib3.util.queue` module | removed | removed | V | NONE | [1.26.18 util/queue.py](https://github.com/urllib3/urllib3/blob/1.26.18/src/urllib3/util/queue.py) |
| 8 | `Retry.BACKOFF_MAX`, `util.ssl_.DEFAULT_CIPHERS`, `util.ssl_.HAS_SNI`, `HTTPResponse.from_httplib`, `contrib.appengine`, `contrib.ntlmpool` | renamed to `DEFAULT_BACKOFF_MAX` / removed | removed | V | CL | [CHANGES.rst](https://github.com/urllib3/urllib3/blob/2.0.7/CHANGES.rst) |

- Not-affected traps: `urllib3.PoolManager().request("GET", url, fields={…}, headers={…})` (keywords), `resp.status`, `resp.data`, `resp.headers["x"]`, `Retry(total=3, backoff_factor=0.5, allowed_methods=[…])`, `urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)` — [2.0.7 response.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/response.py).

#### C06 · libxml2 `v2.11.5` → `v2.12.0` (C)

Repo https://github.com/GNOME/libxml2 — a **GitHub mirror**: the README at the tag says the git repository and issue tracker are on GNOME's GitLab — [README.md](https://github.com/GNOME/libxml2/blob/v2.12.0/README.md). 396 files +12526 −14692; `include/` 34 files +598 −776 — [compare](https://github.com/GNOME/libxml2/compare/v2.11.5...v2.12.0). Changelog: `NEWS` (commit-title granularity); API: `include/libxml/*.h`.

| # | API element | v2.11.5 → v2.12.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `xmlStructuredErrorFunc` (callback type for `xmlSetStructuredErrorFunc`) | `(void *userData, xmlErrorPtr error)` → `(void *userData, const xmlError *error)` → existing handlers have an incompatible pointer type (C warning, error with newer GCC defaults or in C++) | signature | V | CL-generic ("some API functions now expect or return a const xmlError struct"; typedef not named) | [v2.11.5 xmlerror.h L858](https://github.com/GNOME/libxml2/blob/v2.11.5/include/libxml/xmlerror.h#L858), [v2.12.0 L859](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/xmlerror.h#L859), [NEWS](https://github.com/GNOME/libxml2/blob/v2.12.0/NEWS) |
| 2 | `xmlGetLastError()` | returns `xmlErrorPtr` → `const xmlError *` → `xmlErrorPtr e = xmlGetLastError();` discards const | signature | V | CL | [v2.12.0 xmlerror.h L931-932](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/xmlerror.h#L931-L932) |
| 3 | header include graph | at v2.11.5 `tree.h`, `xpath.h`, `xmlwriter.h`, `xmlerror.h`, `uri.h`, `encoding.h`, `xmlIO.h`, `hash.h` all transitively pull in `parser.h`, `tree.h`, `xmlerror.h`, `globals.h`; at v2.12.0 `tree.h` no longer reaches `parser.h` / `xmlerror.h`, `xpath.h` and `xmlwriter.h` no longer reach `parser.h`, `xmlerror.h` reaches only `xmlversion.h` → a file that includes only `<libxml/tree.h>` but calls `xmlReadFile()` / `xmlCleanupParser()` no longer sees their declarations | header | V (closure computed statically with a script over the headers at both tags) | CL-generic ("certain headers won't include other headers as before"; no list) | [v2.11.5 tree.h](https://github.com/GNOME/libxml2/blob/v2.11.5/include/libxml/tree.h), [v2.12.0 tree.h](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/tree.h), [NEWS](https://github.com/GNOME/libxml2/blob/v2.12.0/NEWS) |
| 4 | `<stdlib.h>` via libxml headers | v2.11.5 `parser.h` / `tree.h` transitively include `<stdlib.h>`; v2.12.0 `parser.h` does not → client code that calls `malloc` / `free` / `atoi` / `exit` without its own `#include <stdlib.h>` breaks | header (transitive) | V | NONE (system header not mentioned) | [v2.12.0 parser.h](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/parser.h) |
| 5 | globals `xmlKeepBlanksDefaultValue`, `xmlLoadExtDtdDefaultValue`, `xmlSubstituteEntitiesDefaultValue`, `xmlDoValidityCheckingDefaultValue`, `xmlLineNumbersDefaultValue`, `xmlPedanticParserDefaultValue`, `xmlLastError` | now declared through the `XML_OP` macro with `XML_DEPRECATED` → `-Wdeprecated-declarations` (breaks `-Werror` builds) | macro-mediated deprecation | V | CL ("globals: Deprecate xmlLastError", "parser: Deprecate global parser options") | [v2.12.0 parser.h](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/parser.h), [NEWS](https://github.com/GNOME/libxml2/blob/v2.12.0/NEWS) |
| 6 | `xmlKeepBlanksDefault()`, `xmlSubstituteEntitiesDefault()`, `xmlPedanticParserDefault()`, `xmlLineNumbersDefault()` | gained `XML_DEPRECATED` | deprecation | V | CL-generic (same NEWS line as 5; functions not named) | [v2.12.0 parser.h L910-925](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/parser.h#L910-L925), [v2.11.5 parser.h L853-861](https://github.com/GNOME/libxml2/blob/v2.11.5/include/libxml/parser.h#L853-L861) |
| 7 | input without encoding declaration containing invalid UTF-8 | "parser: Stop switching to ISO-8859-1 on encoding errors" | silent | D | CL | [NEWS](https://github.com/GNOME/libxml2/blob/v2.12.0/NEWS) |

- Not-affected traps: a file that includes `<libxml/parser.h>`, `<libxml/tree.h>` and `<stdlib.h>` explicitly and uses `xmlReadFile` / `xmlReadMemory`, `xmlDocGetRootElement`, `xmlNodeGetContent`, `xmlFree`, `xmlFreeDoc`, `xmlInitParser`, `xmlCleanupParser` (none deprecated at v2.12.0); `xmlSetGenericErrorFunc` (signature unchanged) — [v2.12.0 parser.h](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/parser.h).

#### C07 · PyYAML `5.4.1` → `6.0` (Python)

Repo https://github.com/yaml/pyyaml (bare tags; odd extra tags `5.4.1.1`, `dec-11`, `4.1-retracted`). Whole repo 97 files +2458 −10091, but the Python 3 package **moved from `lib3/yaml/` to `lib/yaml/`** (the Python 2 `lib/` was deleted); the real diff `git diff 5.4.1:lib3/yaml 6.0:lib/yaml` is 4 files +10 −47 — [5.4.1 lib3/yaml](https://github.com/yaml/pyyaml/tree/5.4.1/lib3/yaml), [6.0 lib/yaml](https://github.com/yaml/pyyaml/tree/6.0/lib/yaml). Changelog: `CHANGES` (PR titles only).

| # | API element | 5.4.1 → 6.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `yaml.load(stream)` without `Loader` | `def load(stream, Loader=None)` (warning + FullLoader) → `def load(stream, Loader)` → TypeError | signature | V | CL ("always require `Loader` arg to `yaml.load()`") | [5.4.1 L103](https://github.com/yaml/pyyaml/blob/5.4.1/lib3/yaml/__init__.py#L103), [6.0 L74](https://github.com/yaml/pyyaml/blob/6.0/lib/yaml/__init__.py#L74), [CHANGES L17](https://github.com/yaml/pyyaml/blob/6.0/CHANGES#L17) |
| 2 | `yaml.load_all(stream)` without `Loader` | same change | signature | V | CL-generic (entry names only `yaml.load()`; Releases page likewise [W]) | [5.4.1 L118](https://github.com/yaml/pyyaml/blob/5.4.1/lib3/yaml/__init__.py#L118), [6.0 L85](https://github.com/yaml/pyyaml/blob/6.0/lib/yaml/__init__.py#L85), [release 6.0](https://github.com/yaml/pyyaml/releases/tag/6.0) |
| 3 | `yaml.YAMLLoadWarning` | class removed → `warnings.simplefilter("ignore", yaml.YAMLLoadWarning)` raises AttributeError | removed | V | NONE (not in CHANGES, not on the Releases page [W]) | [5.4.1 L40](https://github.com/yaml/pyyaml/blob/5.4.1/lib3/yaml/__init__.py#L40), [6.0 __init__.py](https://github.com/yaml/pyyaml/blob/6.0/lib/yaml/__init__.py) |
| 4 | implicit float resolver | `.` and `._` no longer resolve as float | silent | V | CL (PR 497) | [6.0 resolver.py](https://github.com/yaml/pyyaml/blob/6.0/lib/yaml/resolver.py), [CHANGES](https://github.com/yaml/pyyaml/blob/6.0/CHANGES) |

- Not-affected traps: `yaml.safe_load(s)`, `yaml.load(s, Loader=yaml.SafeLoader)`, `yaml.full_load`, `yaml.dump`, and — the best trap — `yaml.warnings({'YAMLLoadWarning': False})`, which still exists at 6.0 — [6.0 L24](https://github.com/yaml/pyyaml/blob/6.0/lib/yaml/__init__.py#L24).

#### C08 · click `8.1.8` → `8.2.0` (Python)

Repo https://github.com/pallets/click (bare tags; a branch-like tag `8.0.x` exists). 104 files +5071 −3827 — [compare](https://github.com/pallets/click/compare/8.1.8...8.2.0). Changelog: `CHANGES.rst` (detailed); API: `src/click/core.py`, `decorators.py`, `testing.py`, `exceptions.py`.

| # | API element | 8.1.8 → 8.2.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `@click.command()` on `def sync_command(): …` | generated name `sync-command` → `sync` (suffixes `_command`, `_cmd`, `_group`, `_grp` stripped) → the CLI sub-command name changes | silent | V | CL | [decorators.py L177-196](https://github.com/pallets/click/blob/8.2.0/src/click/decorators.py#L177-L196), [CHANGES.rst L30-32](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst#L30-L32) |
| 2 | `CliRunner(mix_stderr=False)` | parameter removed (stderr always captured separately) | removed | V | CL | [CHANGES.rst L42-45](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst#L42-L45), [testing.py](https://github.com/pallets/click/blob/8.2.0/src/click/testing.py) |
| 3 | `no_args_is_help=True` invoked with no args — exit code | `echo(ctx.get_help()); ctx.exit()` (exit 0) → `raise NoArgsIsHelpError(ctx)` (a `UsageError`, exit 2) | silent | V | CL | [8.1.8 core.py L1409-1411](https://github.com/pallets/click/blob/8.1.8/src/click/core.py#L1409-L1411), [8.2.0 core.py L1190-1191](https://github.com/pallets/click/blob/8.2.0/src/click/core.py#L1190-L1191), [CHANGES.rst L59-61](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst#L59-L61) |
| 4 | same case — output stream | help text written to stdout → written with `err=True` (stderr) by `NoArgsIsHelpError.show` | silent | V | NONE (the entry speaks only of the exit code) | [exceptions.py L268-274](https://github.com/pallets/click/blob/8.2.0/src/click/exceptions.py#L268-L274) |
| 5 | `click.BaseCommand`, `click.MultiCommand`, `Context.protected_args`, `click.__version__` | deprecated (DeprecationWarning on access) | deprecation | V | CL | [CHANGES.rst L12-23](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst#L12-L23) |
| 6 | `Context.close` | now called on exit → `call_on_close` callbacks / `with_resource` clean-ups run at exit | behaviour | D | CL | [CHANGES.rst L48](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst#L48) |

- Not-affected traps: `@click.command(name="sync-command")` (explicit name), a function simply named `sync`, `@click.option("--count", default=1, type=int)`, `CliRunner().invoke(cli, […]).exit_code` — [decorators.py](https://github.com/pallets/click/blob/8.2.0/src/click/decorators.py).

#### C09 · ws `7.5.10` → `8.0.0` (JavaScript)

Repo https://github.com/websockets/ws (bare tags). 31 files +1683 −1605 — [compare](https://github.com/websockets/ws/compare/7.5.10...8.0.0). **No changelog file in the repo** (root at `8.0.0`: `README.md`, `SECURITY.md`, `doc/`, `lib/`, …); the breaking list is only on the GitHub Releases page, which does state "Text messages and close reasons are no longer decoded to strings" [W] — [tree 8.0.0](https://github.com/websockets/ws/tree/8.0.0), [release 8.0.0](https://github.com/websockets/ws/releases/tag/8.0.0). API reference: `doc/ws.md`; source: `lib/receiver.js`, `lib/websocket.js`.

| # | API element | 7.5.10 → 8.0.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `ws.on('message', (data) => …)` for text frames | `emit('message', buf.toString())` (a string) → `emit('message', buf, false)` (a Buffer plus `isBinary`) → `data === 'ping'`, `typeof data === 'string'`, `data.startsWith(…)`, `data.split(…)` silently stop working | silent type change | V | REL | [7.5.10 receiver.js L517](https://github.com/websockets/ws/blob/7.5.10/lib/receiver.js#L517), [8.0.0 receiver.js L517](https://github.com/websockets/ws/blob/8.0.0/lib/receiver.js#L517), [doc/ws.md L322](https://github.com/websockets/ws/blob/8.0.0/doc/ws.md#L322) |
| 2 | relay pattern `client.send(data)` inside a message handler | the relayed value is now a Buffer, so without `{binary: isBinary}` a text message is forwarded as a binary frame | silent (transitive through 1) | V (source of 1) | REL | [8.0.0 receiver.js L502-517](https://github.com/websockets/ws/blob/8.0.0/lib/receiver.js#L502-L517) |
| 3 | `ws.on('close', (code, reason) => …)` | `reason` string → Buffer (`emit('conclude', code, buf.toString())` → `emit('conclude', code, buf)`; empty reason `''` → `EMPTY_BUFFER`) → `reason === ''` or `reason.length ? … ` string logic changes | silent type change | V | REL | [7.5.10 receiver.js L536-571](https://github.com/websockets/ws/blob/7.5.10/lib/receiver.js#L536-L571), [8.0.0 receiver.js L536-571](https://github.com/websockets/ws/blob/8.0.0/lib/receiver.js#L536-L571), [doc/ws.md L305-308](https://github.com/websockets/ws/blob/8.0.0/doc/ws.md#L305-L308) |
| 4 | `new WebSocket(url)` with an invalid URL | 7.5.10 builds `new Error('Invalid URL: …')` (L621); 8.0.0 throws `SyntaxError` for an invalid URL, a protocol other than `ws:` / `wss:` / `ws+unix:`, an empty pathname, or a URL with a fragment (L615-635) → `catch` blocks / tests that match the old error type or expect no exception for `ws://host#frag` change | behaviour | V | REL | [7.5.10 websocket.js L621](https://github.com/websockets/ws/blob/7.5.10/lib/websocket.js#L621), [8.0.0 websocket.js L615-635](https://github.com/websockets/ws/blob/8.0.0/lib/websocket.js#L615-L635) |

- Not-affected traps: `JSON.parse(data)` (a Buffer is coerced to a string), `console.log('%s', data)`, `ws.send('text')`, `wss.on('connection', (ws, req) => …)` — [doc/ws.md](https://github.com/websockets/ws/blob/8.0.0/doc/ws.md).

#### C10 · golang-jwt `v4.5.0` → `v5.0.0` (Go)

Repo https://github.com/golang-jwt/jwt (import path `…/jwt/v4` → `…/jwt/v5`). 49 files +2046 −1075 — [compare](https://github.com/golang-jwt/jwt/compare/v4.5.0...v5.0.0). Docs: `MIGRATION_GUIDE.md` (detailed), `VERSION_HISTORY.md` (stops at 4.0.0 and points to GitHub releases); API: `token.go`, `claims.go`, `parser.go`, `errors.go`, `validator.go`, `map_claims.go`.

| # | API element | v4.5.0 → v5.0.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `jwt.StandardClaims` | removed; use `jwt.RegisteredClaims` | removed | V | CL | [MIGRATION_GUIDE.md](https://github.com/golang-jwt/jwt/blob/v5.0.0/MIGRATION_GUIDE.md), [v4 claims.go](https://github.com/golang-jwt/jwt/blob/v4.5.0/claims.go) |
| 2 | custom claims type with `func (c MyClaims) Valid() error` | `Claims` interface no longer has `Valid()`; the parser calls getter methods and an optional `Validate()` (`ClaimsValidator`) → an overridden `Valid()` compiles but is never called, so custom checks are silently skipped | silent | V | CL | [v5 claims.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/claims.go), [v5 validator.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/validator.go) |
| 3 | `iat` claim | validated by default → validated only with parser option `jwt.WithIssuedAt()` | changed default | V | CL | [v5 validator.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/validator.go#L102) |
| 4 | package variable `jwt.TimeFunc` | removed (per-parser `jwt.WithTimeFunc`) → tests that assign `jwt.TimeFunc = …` do not compile | removed | V | NONE by name (0 hits in MIGRATION_GUIDE.md and VERSION_HISTORY.md; not named on the v5.0.0 release page [W]) | [v4 token.go L26](https://github.com/golang-jwt/jwt/blob/v4.5.0/token.go#L26), [release v5.0.0](https://github.com/golang-jwt/jwt/releases/tag/v5.0.0) |
| 5 | `*jwt.ValidationError` and `ValidationErrorExpired` … bit flags | removed; use `errors.Is(err, jwt.ErrTokenExpired)` → `err.(*jwt.ValidationError)` does not compile | removed | V | CL-generic (guide says errors were reworked; type name has 0 hits) | [v4 errors.go L51](https://github.com/golang-jwt/jwt/blob/v4.5.0/errors.go#L51), [v5 errors.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/errors.go) |
| 6 | `SigningMethod.Verify` / `.Sign`, `Token.Signature` | signature string → `[]byte` | signature | V | CL | [v5 signing_method.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/signing_method.go) |
| 7 | `MapClaims.VerifyAudience` / `VerifyExpiresAt` / `VerifyIssuer` | removed | removed | V | CL-generic | [v4 map_claims.go](https://github.com/golang-jwt/jwt/blob/v4.5.0/map_claims.go), [v5 map_claims.go](https://github.com/golang-jwt/jwt/blob/v5.0.0/map_claims.go) |

- Not-affected traps: `jwt.NewWithClaims(jwt.SigningMethodHS256, jwt.MapClaims{…}).SignedString(key)`, `jwt.Parse(str, keyFunc)` + `token.Valid`, `jwt.RegisteredClaims{ExpiresAt: jwt.NewNumericDate(t)}`, `errors.Is(err, jwt.ErrTokenExpired)` (exists at both tags) — [v4 errors.go](https://github.com/golang-jwt/jwt/blob/v4.5.0/errors.go).

#### C11 · curl `curl-7_84_0` → `curl-8_5_0` (C)

Repo https://github.com/curl/curl. **Irregular tag format** `curl-<major>_<minor>_<patch>`. **Very large diff**: 3685 files +124658 −68932; `include/` only 16 files +591 −327 — [compare](https://github.com/curl/curl/compare/curl-7_84_0...curl-8_5_0). Release notes: the `RELEASE-NOTES` file at each tag covers **only that one release**, so a multi-release upgrade needs the file from every intermediate tag; `CHANGES` in git is a stub; also `docs/DEPRECATE.md` and `docs/libcurl/symbols-in-versions` (per-symbol introduced / deprecated / removed versions) — [RELEASE-NOTES at 8.5.0](https://github.com/curl/curl/blob/curl-8_5_0/RELEASE-NOTES), [symbols-in-versions](https://github.com/curl/curl/blob/curl-8_5_0/docs/libcurl/symbols-in-versions). API: `include/curl/*.h`.

| # | API element | 7.84.0 → 8.5.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `CURLOPT_PUT`, `CURLOPT_PROGRESSFUNCTION`, `CURLOPT_HTTPPOST`, `curl_formadd` / `curl_formfree`, `CURLOPT_PROTOCOLS`, `CURLOPT_REDIR_PROTOCOLS`, `CURLOPT_DNS_USE_GLOBAL_CACHE`, `CURLOPT_RANDOM_FILE`, `CURLOPT_EGDSOCKET`, `CURLOPT_IOCTLFUNCTION`, `CURLINFO_CONTENT_LENGTH_DOWNLOAD`, `CURLINFO_SIZE_DOWNLOAD`, `CURLINFO_SPEED_DOWNLOAD`, `CURLINFO_LASTSOCKET`, `CURLINFO_PROTOCOL` | still defined, but now wrapped in the new `CURL_DEPRECATED` / `CURLOPTDEPRECATED` macros, active for GCC ≥ 12.1 unless `CURL_DISABLE_DEPRECATION` is defined → `-Wdeprecated-declarations`, fatal with `-Werror` | macro-mediated deprecation | V | CL-generic (7.87.0 notes: "lib: feature deprecation warnings in gcc >= 4.3"; 8.0.0 notes: "curl.h: require gcc 12.1 for the deprecation magic"; no symbol list) | [curl.h L41-49](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h#L41-L49), [L1281](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h#L1281), [7.87.0 notes](https://github.com/curl/curl/blob/curl-7_87_0/RELEASE-NOTES), [8.0.0 notes](https://github.com/curl/curl/blob/curl-8_0_0/RELEASE-NOTES) |
| 2 | `CURL_HTTP_VERSION_3` (same name, same value 30) | header comment "Makes use of explicit HTTP/3 without fallback" → "Use HTTP/3, fallback to HTTP/2 or HTTP/1 if needed"; the old meaning moved to the new `CURL_HTTP_VERSION_3ONLY = 31` | silent semantics | V | CL-generic (7.88.0 notes: "curl.h: add CURL_HTTP_VERSION_3ONLY"; changed meaning of `_3` not spelled out) | [7.84.0 curl.h L2199](https://github.com/curl/curl/blob/curl-7_84_0/include/curl/curl.h#L2199), [8.5.0 curl.h L2263-2268](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h#L2263-L2268), [commit a56d2b0b9](https://github.com/curl/curl/commit/a56d2b0b9) |
| 3 | `CURL_MAX_READ_SIZE` | `524288` → `(10*1024*1024)` (upper bound accepted for `CURLOPT_BUFFERSIZE`) | changed constant | V | CL (7.88.0 notes: "curl.h: allow up to 10M buffer size") | [7.84.0 curl.h L234](https://github.com/curl/curl/blob/curl-7_84_0/include/curl/curl.h#L234), [8.5.0 curl.h L244](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h#L244), [commit 5cb63da77](https://github.com/curl/curl/commit/5cb63da77) |
| 4 | `CURL_WIN32` | defined by `curl.h` on Windows → no longer defined → client `#ifdef CURL_WIN32` blocks silently compile out | macro removed | V | CL (one line in 8.5.0 notes; removal recorded in symbols-in-versions) | [7.84.0 curl.h L45](https://github.com/curl/curl/blob/curl-7_84_0/include/curl/curl.h#L45), [commit e9a7d4a1c](https://github.com/curl/curl/commit/e9a7d4a1c), [8.5.0 notes](https://github.com/curl/curl/blob/curl-8_5_0/RELEASE-NOTES) |
| 5 | NSS and GSKit TLS backends | removed (8.3.0) | removed feature | D | CL | [8.3.0 notes](https://github.com/curl/curl/blob/curl-8_3_0/RELEASE-NOTES) |

- Not-affected traps: `CURLOPT_FTP_RESPONSE_TIMEOUT` (now a `#define` alias of `CURLOPT_SERVER_RESPONSE_TIMEOUT`), `CURLE_CONV_FAILED` (alias), plain `curl_easy_init` / `curl_easy_setopt` with `CURLOPT_URL`, `CURLOPT_WRITEFUNCTION`, `CURLOPT_FOLLOWLOCATION`, `CURLOPT_TIMEOUT`, `CURLOPT_HTTPHEADER`, `CURLOPT_XFERINFOFUNCTION`, `curl_mime_*`, `CURLINFO_CONTENT_LENGTH_DOWNLOAD_T` — [8.5.0 curl.h](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h).

#### C12 · Mbed TLS `v2.28.8` → `v3.6.0` (C)

Repo https://github.com/Mbed-TLS/mbedtls — **moved organisation**: the old URL `https://github.com/ARMmbed/mbedtls` still answers `git ls-remote --tags` with byte-identical output (292 tag names; re-checked 2026-12-23); **dual tag names** `v3.6.0` and `mbedtls-3.6.0` peel to the same commit `2ca6c285`. **Very large diff**: 1091 files +307488 −110228 (`include/`: 20 added, 20 deleted, 75 modified, 1 renamed) — [compare](https://github.com/Mbed-TLS/mbedtls/compare/v2.28.8...v3.6.0). Docs: `ChangeLog`, `docs/3.0-migration-guide.md`; API: `include/mbedtls/*.h`, `include/psa/*.h`.

| # | API element | v2.28.8 → v3.6.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `#include "mbedtls/config.h"` | header renamed to `mbedtls/mbedtls_config.h` (use `mbedtls/build_info.h`) | removed header | V | CL | [migration guide](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/docs/3.0-migration-guide.md), [v3.6.0 include/mbedtls](https://github.com/Mbed-TLS/mbedtls/tree/v3.6.0/include/mbedtls) |
| 2 | `mbedtls_sha256_ret()`, `mbedtls_sha256_starts_ret()` … | `_ret` variants removed; `mbedtls_sha256()` now returns `int` (was a deprecated `void`). `include/mbedtls/compat-2.x.h` has `#define mbedtls_sha256_ret mbedtls_sha256` but nothing includes it automatically | removed / signature | V | CL | [v3.6.0 sha256.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/sha256.h), [compat-2.x.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/compat-2.x.h) |
| 3 | `mbedtls_pk_parse_key(ctx, key, keylen, pwd, pwdlen)` | two new trailing parameters `f_rng, p_rng` | signature | V | CL | [v3.6.0 pk.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/pk.h) |
| 4 | `mbedtls_rsa_init(ctx, padding, hash_id)` | → `mbedtls_rsa_init(ctx)` (+ `mbedtls_rsa_set_padding`) | signature | V | CL | [v3.6.0 rsa.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/rsa.h) |
| 5 | `mbedtls_ecdsa_write_signature(…)` | new `size_t sig_size` parameter before `slen` | signature | V | CL-generic (guide: signature functions now take the output buffer size; the parameter name has 0 hits) | [v3.6.0 ecdsa.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/ecdsa.h) |
| 6 | direct struct field access, e.g. `rsa.len`, `ssl->state` | fields wrapped as `MBEDTLS_PRIVATE(len)`, `MBEDTLS_PRIVATE(state)` → no such member | macro-mediated | V | CL ("Most structure fields are now private") | [v3.6.0 rsa.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/rsa.h), [v3.6.0 ssl.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/ssl.h) |
| 7 | headers `certs.h`, `havege.h`, `md2.h`, `md4.h`, `arc4.h`, `blowfish.h`, `xtea.h`, `net.h`, `pkcs11.h`, `compat-1.3.h` | deleted | removed header | V | CL (ChangeLog: "Remove certs module from the API"; `certs.h` literal has 0 hits in the migration guide) | [ChangeLog](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/ChangeLog), [v2.28.8 include/mbedtls](https://github.com/Mbed-TLS/mbedtls/tree/v2.28.8/include/mbedtls) |
| 8 | default build configuration | `MBEDTLS_SSL_PROTO_TLS1_3` enabled in the default `mbedtls_config.h`; `ssl.h` documentation requires `psa_crypto_init()` before `mbedtls_ssl_setup` / handshake when TLS 1.3 is enabled → a 2.x-style TLS client that never calls `psa_crypto_init()` is affected only through the default configuration | changed default (transitive) | V (config + header text) | CL for the default ("The TLS 1.3 protocol is now enabled in the default configuration"); the client-side consequence is only in header docs | [v3.6.0 mbedtls_config.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/mbedtls_config.h#L1794), [ChangeLog](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/ChangeLog) |
| 9 | `mbedtls_ssl_conf_min_version()` | now `MBEDTLS_DEPRECATED`; `mbedtls_ssl_conf_min_tls_version()` new; `MBEDTLS_SSL_MINOR_VERSION_1` removed | deprecation | V | CL | [v3.6.0 ssl.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/ssl.h#L4342) |

- Not-affected traps: `mbedtls_entropy_init`, `mbedtls_ctr_drbg_seed` / `_random`, `mbedtls_ssl_config_defaults`, `mbedtls_ssl_set_bio`, `mbedtls_ssl_read` / `_write`, `mbedtls_x509_crt_parse`, `mbedtls_md(mbedtls_md_info_from_type(MBEDTLS_MD_SHA256), …)`, `mbedtls_base64_encode`, `mbedtls_net_connect` (`net_sockets.h`, not the deleted `net.h`) — [v3.6.0 include/mbedtls](https://github.com/Mbed-TLS/mbedtls/tree/v3.6.0/include/mbedtls).

#### C13 · Pillow `9.5.0` → `10.0.0` (Python)

Repo https://github.com/python-pillow/Pillow (bare tags). 146 files +2023 −2127 — [compare](https://github.com/python-pillow/Pillow/compare/9.5.0...10.0.0). **Two documentation levels in the repo**: `CHANGES.rst` has the single line "Remove deprecations for Pillow 10.0.0 #7059, #7080" with no API names, while `docs/releasenotes/10.0.0.rst` lists every removed name — [CHANGES.rst L119](https://github.com/python-pillow/Pillow/blob/10.0.0/CHANGES.rst#L119), [releasenotes/10.0.0.rst](https://github.com/python-pillow/Pillow/blob/10.0.0/docs/releasenotes/10.0.0.rst). API: `src/PIL/*.py`.

| # | API element | 9.5.0 → 10.0.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `Image.ANTIALIAS`, `Image.LINEAR`, `Image.CUBIC` | served by a deprecating module `__getattr__` → gone (AttributeError) | removed | V | CL (release-notes file only; not named in CHANGES.rst) | [9.5.0 Image.py L63-78](https://github.com/python-pillow/Pillow/blob/9.5.0/src/PIL/Image.py#L63-L78), [releasenotes L42-53](https://github.com/python-pillow/Pillow/blob/10.0.0/docs/releasenotes/10.0.0.rst#L42-L53) |
| 2 | `ImageDraw.Draw.textsize()`, `.multiline_textsize()` | removed; use `textbbox()` / `textlength()` | removed | V | CL (release notes L97) | [9.5.0 ImageDraw.py L648](https://github.com/python-pillow/Pillow/blob/9.5.0/src/PIL/ImageDraw.py#L648), [10.0.0 ImageDraw.py](https://github.com/python-pillow/Pillow/blob/10.0.0/src/PIL/ImageDraw.py) |
| 3 | `FreeTypeFont.getsize()`, `.getoffset()`, `.getsize_multiline()`, `ImageFont.getsize()` | removed; use `getbbox()` / `getlength()` | removed | V | CL (release notes L93-96) | [10.0.0 ImageFont.py](https://github.com/python-pillow/Pillow/blob/10.0.0/src/PIL/ImageFont.py) |
| 4 | text longer than 1 000 000 characters passed to ImageFont | new `ImageFont.MAX_STRING_LENGTH = 1_000_000` → ValueError | new limit | V | CL (release notes L173) | [10.0.0 ImageFont.py L44-56](https://github.com/python-pillow/Pillow/blob/10.0.0/src/PIL/ImageFont.py#L44-L56) |

- Not-affected traps (look deprecated, are not removed): `Image.LANCZOS`, `Image.BICUBIC`, `Image.BILINEAR`, `Image.NEAREST`, `Image.FLIP_LEFT_RIGHT` remain module-level constants at 10.0.0; `Image.Resampling.LANCZOS`, `font.getbbox()`, `draw.textbbox()`, `draw.textlength()`, `Image.open().resize((w, h)).save(path)` — [10.0.0 Image.py L196-198](https://github.com/python-pillow/Pillow/blob/10.0.0/src/PIL/Image.py#L196-L198).

#### C14 · serde_yaml `0.8.26` → `0.9.0` (Rust)

Repo https://github.com/dtolnay/serde-yaml (bare tags). 29 files +4820 −1716 — [compare](https://github.com/dtolnay/serde-yaml/compare/0.8.26...0.9.0). **No changelog file**; the README says release notes are under GitHub releases, and the 0.9.0 release page does list all items below [W] — [README](https://github.com/dtolnay/serde-yaml/blob/0.9.0/README.md), [release 0.9.0](https://github.com/dtolnay/serde-yaml/releases/tag/0.9.0). API: `src/lib.rs`, `src/ser.rs`, `src/value/`.

| # | API element | 0.8.26 → 0.9.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `serde_yaml::to_vec` | removed | removed | V | REL | [0.8.26 lib.rs](https://github.com/dtolnay/serde-yaml/blob/0.8.26/src/lib.rs#L104), [0.9.0 lib.rs](https://github.com/dtolnay/serde-yaml/blob/0.9.0/src/lib.rs) |
| 2 | `enum serde_yaml::Value` | new variant `Tagged(Box<TaggedValue>)` → exhaustive `match` without wildcard no longer compiles | signature | V | REL | [0.9.0 src/value](https://github.com/dtolnay/serde-yaml/tree/0.9.0/src/value) |
| 3 | serialising enums with data | single-key map `Variant: value` → YAML tag `!Variant value`; old documents no longer deserialize | silent wire format | V | REL (also README: "Enums serialize using YAML's `!tag` syntax") | [0.8.26 ser.rs](https://github.com/dtolnay/serde-yaml/blob/0.8.26/src/ser.rs#L587), [0.9.0 ser.rs](https://github.com/dtolnay/serde-yaml/blob/0.9.0/src/ser.rs) |
| 4 | `serde_yaml::to_string` output | leading `---\n` no longer emitted (README example `"---\nx: 1.0\ny: 2.0\n"` → `"x: 1.0\ny: 2.0\n"`) | silent output | V (README examples at both tags) | REL | [0.8.26 README](https://github.com/dtolnay/serde-yaml/blob/0.8.26/README.md), [0.9.0 README](https://github.com/dtolnay/serde-yaml/blob/0.9.0/README.md) |

- Not-affected traps: `serde_yaml::from_str::<Config>(s)` for plain structs / maps / sequences, `value["key"]` indexing, `to_writer` — [0.9.0 lib.rs](https://github.com/dtolnay/serde-yaml/blob/0.9.0/src/lib.rs).

#### C15 · rust-base64 `v0.13.1` → `v0.21.0` (Rust)

Repo https://github.com/marshallpierce/rust-base64 (v-prefixed tags). 41 files +4560 −4401 — [compare](https://github.com/marshallpierce/rust-base64/compare/v0.13.1...v0.21.0). Changelog: `RELEASE-NOTES.md` (with a migration and a padding table); API: `src/lib.rs` re-exports.

| # | API element | v0.13.1 → v0.21.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `base64::encode_config`, `decode_config`, `*_config_buf`, `*_config_slice` | removed; `Engine` trait methods instead | removed | V | CL | [v0.13.1 lib.rs](https://github.com/marshallpierce/rust-base64/blob/v0.13.1/src/lib.rs#L88-L95), [RELEASE-NOTES.md](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/RELEASE-NOTES.md) |
| 2 | `base64::Config`, `base64::CharacterSet`, crate-root `base64::STANDARD`, `URL_SAFE`, `URL_SAFE_NO_PAD` | removed; `base64::engine::general_purpose::{STANDARD, …}` | removed | V | CL | [v0.21.0 lib.rs](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/src/lib.rs) |
| 3 | `base64::encode(x)`, `base64::decode(x)` | still present, `#[deprecated(since = "0.21.0")]` → warning only | deprecation (trap for "removed") | V | CL | [v0.21.0 decode.rs L89-93](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/src/decode.rs#L89-L93) |
| 4 | `base64::decode("YQ")` (unpadded input) | padding-indifferent → error, because `decode` now uses the `STANDARD` engine whose decode padding mode is `RequireCanonical` | silent | V | CL (padding table) | [general_purpose/mod.rs](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/src/engine/general_purpose/mod.rs#L259) |

- Not-affected trap: `base64::decode` of canonically padded input and `base64::encode(bytes)` (same output, deprecation warning only) — [v0.21.0 decode.rs](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/src/decode.rs).

#### C16 · Gson `gson-parent-2.10` → `gson-parent-2.11.0` (Java)

Repo https://github.com/google/gson. **Prefixed tags** `gson-parent-<version>` (older: `gson-2.4`, oldest bare `1.7`). 283 files +24816 −14065; `gson/src/main` 86 files +7251 −5227, most of it google-java-format re-formatting noise — [compare](https://github.com/google/gson/compare/gson-parent-2.10...gson-parent-2.11.0). **In-repo changelog is truncated**: `CHANGELOG.md` says "The change log for versions newer than 2.10 is available only on the GitHub Releases page" — [CHANGELOG.md](https://github.com/google/gson/blob/gson-parent-2.11.0/CHANGELOG.md).

| # | API element | 2.10 → 2.11.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `new TypeToken<List<T>>() {}` inside a generic method / class | accepted → IllegalArgumentException "TypeToken type argument must not contain a type variable…" unless system property `gson.allowCapturingTypeVariables=true` | silent (runtime) | V | REL ("TypeToken can no longer capture type variables by default" [W]; the system property is not named there) | [TypeToken.java L88-137](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/src/main/java/com/google/gson/reflect/TypeToken.java#L88-L137), [release 2.11.0](https://github.com/google/gson/releases/tag/gson-parent-2.11.0) |
| 2 | Maven dependencies of `gson` | new dependency `com.google.errorprone:error_prone_annotations:2.27.0` | transitive | V | REL [W] | [gson/pom.xml L50-54](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/pom.xml#L50-L54) |
| 3 | `JsonReader.setLenient(boolean)`, `GsonBuilder.setDateFormat(int)` | now `@Deprecated` (new `Strictness` API) | deprecation | V | REL-partial (Strictness API announced; the deprecations are not named [W]) | [JsonReader.java](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/src/main/java/com/google/gson/stream/JsonReader.java), [GsonBuilder.java](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/src/main/java/com/google/gson/GsonBuilder.java) |

- Not-affected traps: `new TypeToken<List<String>>() {}` (no type variable), `gson.fromJson(json, Foo.class)`, `gson.toJson(obj)`, `JsonParser.parseString`, `GsonBuilder.setLenient()` (not annotated deprecated at 2.11.0) — [GsonBuilder.java](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/src/main/java/com/google/gson/GsonBuilder.java).

#### C17 · Guava `v20.0` → `v23.0` (Java)

Repo https://github.com/google/guava (v-prefixed tags plus non-version tags such as `release`, `failureaccess-v1.0.1`). `git diff --name-status`: 1485 added, 16 deleted, 541 modified, 4 renamed (the `android/` flavour tree was added) — [compare](https://github.com/google/guava/compare/v20.0...v23.0). **No changelog file in the repo**; the v21.0 release page mentions the Java 8 requirement but none of the removals below [W] — [release v21.0](https://github.com/google/guava/releases/tag/v21.0). API: `guava/src/com/google/common/**`.

| # | API element | v20.0 → v23.0 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `com.google.common.base.Objects.toStringHelper(…)` (3 overloads), nested class `Objects.ToStringHelper` | removed; `MoreObjects.toStringHelper` | removed | V | NONE in-repo; not on the v21.0 page [W] (v22.0 / v23.0 pages not checked) | [v20.0 Objects.java](https://github.com/google/guava/blob/v20.0/guava/src/com/google/common/base/Objects.java), [v23.0 Objects.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/base/Objects.java) |
| 2 | `Objects.firstNonNull(a, b)` | removed; `MoreObjects.firstNonNull` | removed | V | same as 1 | [v23.0 Objects.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/base/Objects.java) |
| 3 | `MoreExecutors.sameThreadExecutor()` | removed; `directExecutor()` / `newDirectExecutorService()` | removed | V | same as 1 | [v23.0 MoreExecutors.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/util/concurrent/MoreExecutors.java) |
| 4 | `Files.toString(File, Charset)`, 2-argument `Futures.addCallback(future, callback)` | newly `@Deprecated` | deprecation | V | NONE in-repo | [v23.0 Files.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/io/Files.java), [v23.0 Futures.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/util/concurrent/Futures.java) |
| 5 | build target | `pom.xml` source/target 1.6 → 1.8 | platform | V | REL ("This release requires Java 8" [W]) | [v23.0 pom.xml](https://github.com/google/guava/blob/v23.0/pom.xml) |

- Not-affected traps: `Objects.equal`, `Objects.hashCode`; `Throwables.propagate` and `CharMatcher.WHITESPACE` (already `@Deprecated` at v20.0 and still present at v23.0); `MoreObjects.toStringHelper`; 3-argument `Futures.addCallback(f, cb, executor)` — [v23.0 Objects.java](https://github.com/google/guava/blob/v23.0/guava/src/com/google/common/base/Objects.java).

#### C18 · {fmt} `8.1.1` → `10.2.1` (C++)

Repo https://github.com/fmtlib/fmt (bare tags; one legacy `v0.11.0`). 94 files +17551 −14164; `include/` 14 files +6616 −5786 — [compare](https://github.com/fmtlib/fmt/compare/8.1.1...10.2.1). Changelog: `ChangeLog.md` (detailed, every item below is documented in the 9.0.0 / 10.0.0 entries); API: `include/fmt/*.h`.

| # | API element | 8.1.1 → 10.2.1 | Kind | Status | Doc? | Evidence |
|---|---|---|---|---|---|---|
| 1 | `fmt::format("{}", obj)` where `obj` only has `operator<<` and `<fmt/ostream.h>` is included | automatic `operator<<` discovery removed → compile error; opt in with `template <> struct fmt::formatter<T> : fmt::ostream_formatter {};` or `fmt::streamed(obj)` | removed behaviour | V | CL | [8.1.1 ostream.h L84](https://github.com/fmtlib/fmt/blob/8.1.1/include/fmt/ostream.h#L84), [10.2.1 ostream.h](https://github.com/fmtlib/fmt/blob/10.2.1/include/fmt/ostream.h), [ChangeLog.md](https://github.com/fmtlib/fmt/blob/10.2.1/ChangeLog.md) |
| 2 | `fmt::format("{}", unscoped_enum_value)` | implicit conversion to `int` removed → compile error; cast or provide `format_as` | removed behaviour | V | CL | [8.1.1 core.h L1436](https://github.com/fmtlib/fmt/blob/8.1.1/include/fmt/core.h#L1436) |
| 3 | `#include <fmt/locale.h>` | header removed | removed header | V | CL | [10.2.1 include/fmt](https://github.com/fmtlib/fmt/tree/10.2.1/include/fmt) |
| 4 | `"…"_format` literal, `fmt::arg_join` | removed | removed | V | CL | [8.1.1 format.h](https://github.com/fmtlib/fmt/blob/8.1.1/include/fmt/format.h#L3043) |

- Not-affected traps: `fmt::format("{} {}", 42, std::string("x"))`, `fmt::print(stderr, …)`, `fmt::join(vec, ",")`, types with an explicit `fmt::formatter<T>` specialisation, `enum class` values cast with `static_cast<int>` — [10.2.1 include/fmt](https://github.com/fmtlib/fmt/tree/10.2.1/include/fmt).

#### Reserve cases (verified, lower priority)

- **C19 · libpng `v1.2.59` → `v1.6.43` (C)** — repo https://github.com/pnggroup/libpng (moved from `glennrp/libpng`; the old URL returns byte-identical `git ls-remote --tags` output, 1634 tag names, many of them beta / rc tags). 562 files +117842 −50577; `png.h` + `pngconf.h` +2768 −4127. Docs: `CHANGES`, `libpng-manual.txt` sections on 1.2→1.4→1.5→1.6. V: `png_struct` / `png_info` became opaque, so `png_ptr->jmpbuf` and `info_ptr->width` no longer compile (use `png_jmpbuf(png_ptr)`, `png_get_image_width()`); `png_set_gray_1_2_4_to_8` removed (→ `png_set_expand_gray_1_2_4_to_8`); `png_infopp_NULL`, `int_p_NULL`, `png_voidp_NULL` macros removed; `png_set_dither` → `png_set_quantize`. All CL (manual). **Docs-versus-source trap**: the manual says "We removed the obsolete png_check_sig()", yet `png.h` at v1.6.43 still has `#define png_check_sig(sig, n) (png_sig_cmp((sig), 0, (n)) == 0) /* DEPRECATED */` — an analyser that trusts the text reports a false positive — [v1.2.59 png.h](https://github.com/pnggroup/libpng/blob/v1.2.59/png.h), [v1.6.43 png.h L918](https://github.com/pnggroup/libpng/blob/v1.6.43/png.h#L918), [libpng-manual.txt](https://github.com/pnggroup/libpng/blob/v1.6.43/libpng-manual.txt), [compare](https://github.com/pnggroup/libpng/compare/v1.2.59...v1.6.43).
- **C20 · go-redis `v8.11.5` → `v9.0.0` (Go)** — repo https://github.com/redis/go-redis (moved and renamed from `go-redis/redis`; the old URL returns byte-identical `git ls-remote --tags` output, 561 tag names). 134 files +8585 −5141. Changelog: `CHANGELOG.md` (all items below are listed). V: module path `github.com/go-redis/redis/v8` → `github.com/redis/go-redis/v9` (`go.mod`); `Options.IdleTimeout` → `ConnMaxIdleTime`, `MaxConnAge` → `ConnMaxLifetime`, `IdleCheckFrequency` removed; `ZAdd(ctx, key, members ...*Z)` → `...Z`; `Hook` interface `BeforeProcess/AfterProcess/…` → `DialHook/ProcessHook/ProcessPipelineHook`; `Pipeline.Close()` removed; `Client.WithContext` removed. D: context deadline handling now controlled by the new `ContextTimeoutEnabled` option. Traps: `rdb.Get(ctx, k).Result()`, `errors.Is(err, redis.Nil)`, `rdb.Set(ctx, k, v, ttl)` — [v8 commands.go L2281](https://github.com/redis/go-redis/blob/v8.11.5/commands.go#L2281), [v9 commands.go L2336](https://github.com/redis/go-redis/blob/v9.0.0/commands.go#L2336), [v8 options.go](https://github.com/redis/go-redis/blob/v8.11.5/options.go#L92-L105), [v9 options.go](https://github.com/redis/go-redis/blob/v9.0.0/options.go#L91-L124), [v9 redis.go L32-34](https://github.com/redis/go-redis/blob/v9.0.0/redis.go#L32-L34), [CHANGELOG.md](https://github.com/redis/go-redis/blob/v9.0.0/CHANGELOG.md), [compare](https://github.com/redis/go-redis/compare/v8.11.5...v9.0.0).
- **C21 · rand `0.8.5` → `0.9.0` (Rust)** — repo https://github.com/rust-random/rand (bare tags for `rand`, package-prefixed tags such as `rand_core-0.9.1` for sub-crates). 149 files +15139 −10221. `CHANGELOG.md` is very detailed (everything below is CL). V: module `rand::distributions` → `rand::distr`; `thread_rng()` is a deprecated alias of `rng()` and was dropped from `rand::prelude` (so `use rand::prelude::*; thread_rng()` is a hard error while `rand::thread_rng()` only warns); `gen_range` / `gen_bool` remain as deprecated aliases (trap); `SeedableRng::from_entropy` → `from_os_rng`; `from_rng` now takes `&mut impl RngCore` and returns `Self`; `choose` moved from `SliceRandom` to `IndexedRandom`. D: reproducibility-breaking value changes for the same seed (`shuffle`, `SmallRng::seed_from_u64`, `Uniform`) — [0.9.0 lib.rs](https://github.com/rust-random/rand/blob/0.9.0/src/lib.rs#L103-L119), [0.9.0 rng.rs](https://github.com/rust-random/rand/blob/0.9.0/src/rng.rs#L333-L345), [0.8.5 prelude.rs](https://github.com/rust-random/rand/blob/0.8.5/src/prelude.rs#L33), [CHANGELOG.md](https://github.com/rust-random/rand/blob/0.9.0/CHANGELOG.md), [compare](https://github.com/rust-random/rand/compare/0.8.5...0.9.0).
- **C22 · clap `v3.2.25` → `v4.0.0` (Rust)** — repo https://github.com/clap-rs/clap (monorepo: `v4.0.0` for `clap`, plus `clap_complete-v4.5.0`, `clap_lex-…`, `clap_mangen-…`; 673 tag names). 571 files +19445 −52319. `CHANGELOG.md` is very detailed and has a "Subtle changes (i.e. compiler won't catch)" list. V: `Arg::takes_value`, `multiple_values`, `multiple_occurrences`, `min_values`, `validator`, `possible_values` removed; `ArgMatches::value_of`, `is_present`, `occurrences_of` removed. D: `arg!(--flag <value>)` now optional instead of required. Trap: `ArgMatches::get_one::<String>("x")`, `get_flag`, `contains_id` exist at both tags — [v3.2.25 arg_matches.rs](https://github.com/clap-rs/clap/blob/v3.2.25/src/parser/matches/arg_matches.rs#L421), [v4.0.0 arg_matches.rs](https://github.com/clap-rs/clap/blob/v4.0.0/src/parser/matches/arg_matches.rs), [CHANGELOG.md](https://github.com/clap-rs/clap/blob/v4.0.0/CHANGELOG.md), [compare](https://github.com/clap-rs/clap/compare/v3.2.25...v4.0.0).
- **C23 · cJSON `v1.7.18` → `v1.7.19` and `v1.7.15` → `v1.7.18` (C)** — repo https://github.com/DaveGamble/cJSON; single-file API `cJSON.c` / `cJSON.h`; changelog `CHANGELOG.md`. `v1.7.18` → `v1.7.19`: repo 18 files +181 −41, `cJSON.[ch]` +68 −14. V: `parse_number` replaced a 64-byte stack buffer with a heap buffer sized to the numeral (CL-generic: "Allocate memory for the temporary buffer when paring numbers" — the visible consequence, that numerals longer than 63 characters are now parsed, is not stated); `cJSON_Duplicate(item, true)` returns NULL beyond the new `CJSON_CIRCULAR_LIMIT` (10000) (CL); `cJSON_SetValuestring` returns NULL for overlapping strings (CL); `cJSON_DetachItemViaPointer` returns NULL for an unlinked item (CL). `v1.7.15` → `v1.7.18`: repo 15 files +344 −55, `cJSON.[ch]` +52 −12. V: `print_number` prints with `%d` when the value equals its `valueint` (CL: "Print int without decimal places"); `cJSON_InsertItemInArray(array, i, NULL)` returns false; new macro `cJSON_SetBoolValue`. Not-affected trap: a client that only parses and prints documents with short numerals and shallow nesting (`cJSON_Parse`, `cJSON_GetObjectItemCaseSensitive`, `cJSON_IsString`, `cJSON_Print`, `cJSON_Delete`), since the verified changes are confined to the functions named above — [v1.7.19 cJSON.c](https://github.com/DaveGamble/cJSON/blob/v1.7.19/cJSON.c), [compare v1.7.18...v1.7.19](https://github.com/DaveGamble/cJSON/compare/v1.7.18...v1.7.19), [compare v1.7.15...v1.7.18](https://github.com/DaveGamble/cJSON/compare/v1.7.15...v1.7.18), [CHANGELOG.md](https://github.com/DaveGamble/cJSON/blob/v1.7.19/CHANGELOG.md).

### Inferences

- Coverage of the four requested change types, by case: (a) silent behaviour change with unchanged call syntax — C01#3/#5/#6, C02#1–5, C03#3–5, C04#4–9, C05#3/#6, C08#1/#3/#4, C09#1–3, C10#2/#3, C11#2, C14#3/#4, C15#4, C16#1; (b) removed / renamed API — C01–C05, C07, C08, C10–C22; (c) changed default — C03#3/#4, C04#4/#10, C05#3, C10#3, C12#8; (d) not in any in-repo changelog — C01#4–6, C02#5, C03#1–4/#6, C05#4–7, C07#3, C08#4, C10#4, C06#4, C04#9 (off-repo guide only), C17#1–4.
- The most reusable trap pattern is "near-identical spelling, different fate": `res.sendfile` vs `res.sendFile`, `proxies=` vs `proxy=`, `Image.ANTIALIAS` vs `Image.LANCZOS`, `yaml.YAMLLoadWarning` vs `yaml.warnings()`, `Objects.toStringHelper` vs `MoreObjects.toStringHelper`, 2-argument vs 3-argument `Futures.addCallback`, `req.host` vs `req.hostname`. A skill that pattern-matches on names instead of reading the target-tag source will fail these.
- A second trap family is "deprecated but still works" (should be reported as a warning, not as breakage): `base64::encode/decode` at v0.21.0, `rand::thread_rng()` / `gen_range` at 0.9.0, `Throwables.propagate` at Guava v23.0, `png_check_sig` at libpng v1.6.43, curl's `CURL_DEPRECATED` symbols. Ground truth for these should carry a severity field (hard break / warning / silent) so that graders do not reward over-reporting.
- Because runtime consequences here are deduced from source and not executed, the safest expected answers for graders are phrased at the level "this call site is affected because symbol X was removed / its signature or default changed (evidence: path at tag)", not at the level of exact error messages.

### Gaps

- No client program was compiled or run against either version of any library (the assignment forbade building or executing repository code), so every "→ consequence" is unobserved. Before a case is used as ground truth, the eval designer should run the synthetic client against both versions once.
- I did not verify which exact intermediate release introduced each change (for example, which Guava release between 21.0 and 23.0 removed `Objects.toStringHelper`); only the two end tags were compared.
- GitHub Releases pages were checked only for ws 8.0.0, serde_yaml 0.9.0, Gson 2.11.0, go-yaml v3.0.0, Guava v21.0, golang-jwt v5.0.0, PyYAML 6.0 and httpx 0.28.0, and only through a summarising fetch tool; the "NONE" tier for the other cases means "not in the in-repo changelog / migration file", and issue trackers, mailing lists and blog posts were not searched.
- I recalled from memory, but did not verify, that `vary()` throws when called without a field (Express C04#12) and that `allowInvalidAsymmetricKeyTypes` restores the old jsonwebtoken behaviour (the wiki page fetched through the summarising tool does say so [W]).
- Java coverage is thin (Guava, Gson): the SnakeYAML GitHub mirror `snakeyaml/snakeyaml` returned 0 tags from `git ls-remote --tags`, so the well-known SnakeYAML 1.x → 2.0 case could not be verified on GitHub; `jackson-databind`, `commons-lang`, `numpy`, `tokio`, `axios`, `uuid`, `cobra`, `nlohmann/json` and `jinja` were tag-checked or cloned but their diffs were not analysed.

---

## 2. For each case, is the changelog complete — which changes are in it and which are only visible in the source?

### Takeaway

No case had an in-repo changelog that covered every verified change, and the failure modes differ: no changelog file at all (go-yaml, Guava, serde_yaml, ws, gorilla/mux), a changelog that stops at an older version (Gson), per-release notes that must be stitched across tags (curl), one-line generic entries (httpx, libxml2, Pillow's `CHANGES.rst`), and thorough changelogs that still miss individual removals (urllib3, click, PyYAML, jsonwebtoken, golang-jwt). For three of the "no changelog file" repos (ws, serde_yaml, Gson) the GitHub Releases page does carry the information, while for go-yaml v3 it does not.

### Cited Findings

Per-change documentation tiers are in the "Doc?" columns of section 1; this table gives the per-case verdict.

| Case | In-repo changelog artefact at the target tag | Verified changes named there | Verified changes NOT there (tier) |
|---|---|---|---|
| C01 httpx 0.28.0 | [`CHANGELOG.md`](https://github.com/encode/httpx/blob/0.28.0/CHANGELOG.md) | `proxies` / `app` removal, `verify=<str>` / `cert` deprecation, "compact" JSON | `create_ssl_context` signature, `SSLKEYLOGFILE` / cipher handling, `verify=False` + `cert` regression (NONE); `ensure_ascii=False` / `allow_nan=False` (CL-generic) |
| C02 jsonwebtoken v9.0.0 | [`CHANGELOG.md`](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.0/CHANGELOG.md) + wiki migration notes | unsigned-token rejection, RSA key size, key-type validation, Node 12 | non-enumerable `decode` export (NONE; later reverted in v9.0.1) |
| C03 go-yaml v3.0.1 | none; only [`README.md`](https://github.com/go-yaml/yaml/blob/v3.0.1/README.md) "Compatibility" | YAML 1.1 bools, octals | `UnmarshalStrict` / `SetStrict`, `MapSlice` / `MapItem`, default map type, default indent, `FutureLineWrap` (NONE; 0 README hits for `UnmarshalStrict`, `KnownFields`, `MapSlice`, `indent`; release page empty of content [W]) |
| C04 Express v5.1.0 | [`History.md`](https://github.com/expressjs/express/blob/v5.1.0/History.md) (5.x spread over ~10 pre-release entries) | all listed removals, `query parser` default, `req.host`, `res.status`, `res.clearCookie`, dependency notes | `app.listen` error callback (REL: website migration guide only) |
| C05 urllib3 2.0.7 | [`CHANGES.rst`](https://github.com/urllib3/urllib3/blob/2.0.7/CHANGES.rst) 2.0.0 section + [`docs/v2-migration-guide.rst`](https://github.com/urllib3/urllib3/blob/2.0.7/docs/v2-migration-guide.rst) | `method_whitelist`, `getheader(s)`, TLS 1.2 floor, `enforce_content_length`, `DEFAULT_CIPHERS`, `HAS_SNI`, `from_httplib`, contrib removals | `urllib3.packages.six`, `SubjectAltNameWarning`, `urllib3.util.queue`, positional `body` parameter in `request()` (NONE; 0 hits in both files) |
| C06 libxml2 v2.12.0 | [`NEWS`](https://github.com/GNOME/libxml2/blob/v2.12.0/NEWS) | const `xmlError` (generic), deprecation of global parser options and `xmlLastError`, ISO-8859-1 fallback | which headers stopped including which (CL-generic); loss of transitive `<stdlib.h>` (NONE); `xmlStructuredErrorFunc` typedef by name (CL-generic) |
| C07 PyYAML 6.0 | [`CHANGES`](https://github.com/yaml/pyyaml/blob/6.0/CHANGES) (PR titles) | `yaml.load()` requires `Loader`, float resolver, Enum representer | `YAMLLoadWarning` class removal (NONE); `load_all` (CL-generic) |
| C08 click 8.2.0 | [`CHANGES.rst`](https://github.com/pallets/click/blob/8.2.0/CHANGES.rst) | name-suffix stripping, `mix_stderr` removal, exit code 2 for `no_args_is_help`, deprecations | help text moved from stdout to stderr for `no_args_is_help` (NONE) |
| C09 ws 8.0.0 | none in repo; [`doc/ws.md`](https://github.com/websockets/ws/blob/8.0.0/doc/ws.md) is an API reference of the new state only | — | every change (REL: [release page](https://github.com/websockets/ws/releases/tag/8.0.0) lists them [W]) |
| C10 golang-jwt v5.0.0 | [`MIGRATION_GUIDE.md`](https://github.com/golang-jwt/jwt/blob/v5.0.0/MIGRATION_GUIDE.md); [`VERSION_HISTORY.md`](https://github.com/golang-jwt/jwt/blob/v5.0.0/VERSION_HISTORY.md) stops at 4.0.0 | `StandardClaims`, `Claims` interface / `ClaimsValidator`, `iat` default, `[]byte` signatures | `jwt.TimeFunc` removal (NONE by name); `*jwt.ValidationError` removal (CL-generic) |
| C11 curl 8.5.0 | [`RELEASE-NOTES`](https://github.com/curl/curl/blob/curl-8_5_0/RELEASE-NOTES) per tag (one release each) + [`docs/libcurl/symbols-in-versions`](https://github.com/curl/curl/blob/curl-8_5_0/docs/libcurl/symbols-in-versions) | 10M buffer size, `CURL_HTTP_VERSION_3ONLY` added, `CURL_WIN32` dropped, backend removals | list of symbols that now warn (CL-generic); changed meaning of `CURL_HTTP_VERSION_3` (CL-generic) |
| C12 Mbed TLS v3.6.0 | [`ChangeLog`](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/ChangeLog) + [`docs/3.0-migration-guide.md`](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/docs/3.0-migration-guide.md) | `config.h` rename, `_ret` removal, `pk_parse_key` RNG params, `rsa_init`, private fields, TLS 1.3 default | need for `psa_crypto_init()` as a consequence of the new default (header docs only); `sig_size`, `certs.h` by literal name (CL-generic) |
| C13 Pillow 10.0.0 | [`CHANGES.rst`](https://github.com/python-pillow/Pillow/blob/10.0.0/CHANGES.rst) (one generic line) + [`docs/releasenotes/10.0.0.rst`](https://github.com/python-pillow/Pillow/blob/10.0.0/docs/releasenotes/10.0.0.rst) (complete) | all, but only in the release-notes file | nothing missing from the release-notes file; `CHANGES.rst` alone names none of the removed APIs |
| C14 serde_yaml 0.9.0 | none; [`README.md`](https://github.com/dtolnay/serde-yaml/blob/0.9.0/README.md) points to GitHub releases | `!tag` enum syntax (README sentence) | `to_vec`, `Value::Tagged`, leading `---` (REL: [release page](https://github.com/dtolnay/serde-yaml/releases/tag/0.9.0) lists them [W]) |
| C15 rust-base64 v0.21.0 | [`RELEASE-NOTES.md`](https://github.com/marshallpierce/rust-base64/blob/v0.21.0/RELEASE-NOTES.md) | all verified items | none found |
| C16 Gson 2.11.0 | [`CHANGELOG.md`](https://github.com/google/gson/blob/gson-parent-2.11.0/CHANGELOG.md) stops at 2.10 by its own statement | — | every 2.10.1 / 2.11.0 change (REL: [release page](https://github.com/google/gson/releases/tag/gson-parent-2.11.0) [W]; `setLenient` deprecation and the opt-out system property not named there) |
| C17 Guava v23.0 | none | — | all removals (NONE in repo; not named on the [v21.0 release page](https://github.com/google/guava/releases/tag/v21.0) [W]) |
| C18 {fmt} 10.2.1 | [`ChangeLog.md`](https://github.com/fmtlib/fmt/blob/10.2.1/ChangeLog.md) | all verified items | none found |
| C19 libpng v1.6.43 | [`CHANGES`](https://github.com/pnggroup/libpng/blob/v1.6.43/CHANGES), [`libpng-manual.txt`](https://github.com/pnggroup/libpng/blob/v1.6.43/libpng-manual.txt) | all verified items | the manual over-reports: it says `png_check_sig()` was removed although the macro is present at the tag |
| C20 go-redis v9.0.0 | [`CHANGELOG.md`](https://github.com/redis/go-redis/blob/v9.0.0/CHANGELOG.md) | all verified items (L50-73 of the file) | none found |
| C21 rand 0.9.0 | [`CHANGELOG.md`](https://github.com/rust-random/rand/blob/0.9.0/CHANGELOG.md) | all verified items | none found |
| C22 clap v4.0.0 | [`CHANGELOG.md`](https://github.com/clap-rs/clap/blob/v4.0.0/CHANGELOG.md) | all verified items | none found |
| C23 cJSON v1.7.19 | [`CHANGELOG.md`](https://github.com/DaveGamble/cJSON/blob/v1.7.19/CHANGELOG.md) | all verified items | observable consequence of the `parse_number` buffer change (CL-generic) |

- Prior empirical work reports the same incompleteness at scale: for npm, manifesting breaking changes were documented in issue reports, pull requests or changelogs in 78.1% of cases [S] — [Venturini et al., arXiv 2301.04563](https://arxiv.org/pdf/2301.04563).

### Inferences

- Seven distinct "release notes are not enough" situations are available for evals, each needing a different analyst behaviour: (1) no file → read source (C03, C17); (2) no file but Releases page exists → find the page (C09, C14, C16); (3) truncated file that says so (C16); (4) per-release notes → walk intermediate tags (C11); (5) generic one-liner → expand it from the diff (C01#3, C06#3, C11#1, C13); (6) careful changelog with individual omissions → diff the public surface anyway (C05, C07, C08, C10); (7) documentation that claims more than the source did → verify against the target tag (C19).
- Cases whose changelog is complete (C15, C18, C20, C21, C22) are useful as the opposite control: a skill that reads the changelog well should score near 100% there, so a low score isolates a client-mapping problem rather than a change-discovery problem.

### Gaps

- "Not there" was established by keyword greps for the symbol names and by reading the relevant changelog section; an entry that describes a change in entirely different words could have been missed.
- The claims about Releases pages rest on a summarising fetch tool [W]; the raw page text was not read.
- I did not measure changelog completeness quantitatively (for example, share of removed public symbols that are named); the table is per verified item only.

---

## 3. Which upgrade pairs are good negative controls (typical small client NOT affected), and which have breaking changes only in APIs a simple client does not touch?

### Takeaway

Five verified negative controls (two C, one Go, one Python, one JavaScript) range from a three-file diff to a noisy 110-file diff whose header changes are purely syntactic; three further set-ups pair a real breaking upgrade with a client that uses only untouched APIs.

### Cited Findings

Negative controls (expected answer: "no impact on this client"):

- **N1 · zlib `v1.2.13` → `v1.3.1` (C) — noisy diff, no impact.** 110 files +6266 −3667; `zlib.h` + `zconf.h` +204 −205. Almost all header churn is the removal of the K&R `OF((…))` wrapper around prototypes, and the `.c` files change K&R definitions to ANSI ones (e.g. `compress2`, `uncompress`) with the same parameter types; the `OF` macro itself is still defined in `zconf.h` at v1.3.1. ChangeLog 1.3: "Remove K&R function definitions and zlib2ansi". A client using `compress2`, `uncompress`, `compressBound`, `crc32`, `deflateInit` / `deflate` / `deflateEnd`, `inflate*` is not affected. Conditional exceptions: the `Z_ARG` macro was removed, and `z_size_t` on `_WIN64` became `unsigned long long` — [compare](https://github.com/madler/zlib/compare/v1.2.13...v1.3.1), [v1.3.1 zconf.h L295-299](https://github.com/madler/zlib/blob/v1.3.1/zconf.h#L295-L299), [v1.3.1 zlib.h](https://github.com/madler/zlib/blob/v1.3.1/zlib.h), [ChangeLog](https://github.com/madler/zlib/blob/v1.3.1/ChangeLog).
- **N2 · cJSON `v1.7.17` → `v1.7.18` (C) — tiny security patch.** Repo 10 files +92 −10; `cJSON.c` + `cJSON.h` +18 −4: NULL checks in `cJSON_SetValuestring` (returns NULL instead of dereferencing NULL), a bounds check in `parse_object`, freed pointers set to NULL. A client using `cJSON_Parse`, `cJSON_GetObjectItemCaseSensitive`, `cJSON_IsString`, `cJSON_Print`, `cJSON_Delete`, `cJSON_CreateObject`, `cJSON_AddStringToObject` is not affected — [compare](https://github.com/DaveGamble/cJSON/compare/v1.7.17...v1.7.18), [CHANGELOG.md](https://github.com/DaveGamble/cJSON/blob/v1.7.18/CHANGELOG.md).
- **N3 · gorilla/mux `v1.7.4` → `v1.8.0` (Go) — minor version bump, 3 files +29 −3.** Two commits: `98cb6bf` "fix: regression in vars extract for wildcard host (#579)" (`regexp.go`: strips `:port` from the host when extracting host variables) and a doc-comment change in `mux.go`. A path-routing client (`r.HandleFunc("/users/{id}", h).Methods("GET")`, `mux.Vars(r)`) is not affected; only `Host("{sub}.example.com")` variable extraction with a port in the Host header changes. No changelog file — [compare](https://github.com/gorilla/mux/compare/v1.7.4...v1.8.0), [commit 98cb6bf](https://github.com/gorilla/mux/commit/98cb6bf).
- **N4 · PyYAML `6.0` → `6.0.1` (Python) — build-only release.** 9 files +107 −65; the only change under `lib/yaml/` is `__version__ = '6.0'` → `'6.0.1'`; `CHANGES` entry: "pin Cython build dep to < 3.0". No client is affected — [compare](https://github.com/yaml/pyyaml/compare/6.0...6.0.1), [CHANGES](https://github.com/yaml/pyyaml/blob/6.0.1/CHANGES).
- **N5 · jsonwebtoken `v9.0.0` → `v9.0.2` (JavaScript) — patch releases.** 4 files +26 −9; `index.js` (the `decode` export is an ordinary enumerable property again) and `sign.js` (lodash imports split into per-function packages). A sign / verify / decode client is not affected — [compare](https://github.com/auth0/node-jsonwebtoken/compare/v9.0.0...v9.0.2), [CHANGELOG.md](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.2/CHANGELOG.md).

Breaking changes exist, but only in APIs a simple client does not touch:

- **U1 · requests `v2.31.0` → `v2.32.3` (Python).** The package directory moved from `requests/` to `src/requests/` between the tags; the real diff `git diff v2.31.0:requests v2.32.3:src/requests` is 13 files +283 −76, most of it in `adapters.py`. `HTTPAdapter.send()` changed from `conn = self.get_connection(request.url, proxies)` to `conn = self.get_connection_with_tls_context(request, verify, proxies=proxies, cert=cert)`, so a custom `HTTPAdapter` subclass that overrides `get_connection()` is silently bypassed, and `get_connection()` now emits a DeprecationWarning (documented in `HISTORY.md` for 2.32.2). A simple client (`requests.get(url, params=…, timeout=…)`, `Session().post(url, json=…)`, `resp.json()`, `resp.raise_for_status()`) is not affected; a client with a custom transport adapter is — [v2.31.0 adapters.py](https://github.com/psf/requests/blob/v2.31.0/requests/adapters.py), [v2.32.3 adapters.py](https://github.com/psf/requests/blob/v2.32.3/src/requests/adapters.py), [HISTORY.md](https://github.com/psf/requests/blob/v2.32.3/HISTORY.md).
- **U2 · Pillow `9.5.0` → `10.0.0` with a "safe-subset" client.** The definitions of `Image.open(fp, mode="r", formats=None)`, `Image.new(mode, size, color=0)`, `Image.resize(self, size, resample=None, box=None, reducing_gap=None)`, `Image.thumbnail(self, size, resample=Resampling.BICUBIC, reducing_gap=2.0)` and `Image.save(self, fp, format=None, **params)` are textually identical at both tags, and `Image.LANCZOS` / `Image.BICUBIC` still exist, so a thumbnailer that uses only these is unaffected although the same upgrade removes `Image.ANTIALIAS`, `textsize()` and `getsize()` (case C13) — [9.5.0 Image.py](https://github.com/python-pillow/Pillow/blob/9.5.0/src/PIL/Image.py), [10.0.0 Image.py](https://github.com/python-pillow/Pillow/blob/10.0.0/src/PIL/Image.py).
- **U3 · urllib3 `1.26.18` → `2.0.7` with a keyword-argument `PoolManager` client.** `PoolManager().request("GET", url, fields={…}, headers={…})`, `resp.status`, `resp.data`, `resp.headers[...]`, `Retry(total=3, allowed_methods=[…])` exist with the same meaning at both tags, while the same upgrade removes or changes the items in case C05 — [2.0.7 _request_methods.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/_request_methods.py#L69-L78), [2.0.7 response.py](https://github.com/urllib3/urllib3/blob/2.0.7/src/urllib3/response.py).

### Inferences

- N1 is the most discriminating control: a skill that equates "many changed lines in the public header" with "impact" will raise false alarms on a client that is provably unaffected, whereas N2–N5 mostly test that the skill does not invent findings when the diff is small.
- Every case in section 1 doubles as an "untouched API" set-up by writing a client only from its not-affected trap list; U1–U3 are the three I checked most carefully for that purpose.
- For U3, default-level changes (TLS 1.2 floor, `enforce_content_length=True`) still apply to a simple client at run time; an ideal answer says "no source change needed, two default changes to be aware of", so graders should accept low-severity notes there but not "affected call site" claims.

### Gaps

- "Not affected" is a source-reading judgement (identical signatures and no behavioural diff found in the touched functions); no negative control was confirmed by running a client against both versions.
- For N1 I did not review every `.c` change in zlib for subtle behaviour differences beyond the ChangeLog's bug-fix list (inflate / deflate internals changed in 1.3 and 1.3.1).
- I did not find a verified Java or Rust negative control; the Java and Rust repositories examined were all major-change pairs.

---

## 4. What verified examples exist for the hard cases (irregular tag naming, mirrors or moved organisations, very large diffs, non-existent versions, effects through macros / defaults / transitive behaviour)?

### Takeaway

Each of the five requested hard cases has at least one verified example, and the repositories examined yielded six additional traps worth evaluating (duplicate tag spellings, source directory moves, version-pair sensitivity, documentation that contradicts the source, formatting noise, and a GitHub mirror without tags).

### Cited Findings

Tag facts come from `git ls-remote --tags` on 2026-12-23.

(1) Irregular tag naming

- curl uses `curl-7_84_0`, `curl-8_5_0` (underscores, `curl-` prefix) — [tags](https://github.com/curl/curl/tags).
- Express mixes spellings inside one repository: `4.21.2` (no `v`) but `v5.0.0`, `v5.1.0`, `v4.22.1` (with `v`) — [tags](https://github.com/expressjs/express/tags).
- Package-prefixed tags: Gson `gson-parent-2.11.0` (older `gson-2.4`, oldest bare `1.7`); jackson-databind `jackson-databind-2.15.0`; tokio `tokio-1.0.0`; clap monorepo `v4.0.0` next to `clap_complete-v4.5.0`; rand `0.9.0` next to `rand_core-0.9.1` — [gson tags](https://github.com/google/gson/tags), [jackson-databind tags](https://github.com/FasterXML/jackson-databind/tags), [tokio tags](https://github.com/tokio-rs/tokio/tags), [clap tags](https://github.com/clap-rs/clap/tags), [rand tags](https://github.com/rust-random/rand/tags).
- Scheme changed over time: Apache commons-lang `LANG_3_0` → `commons-lang-3.9` → `rel/commons-lang-3.12.0` (a tag name containing a slash) — [tags](https://github.com/apache/commons-lang/tags).
- Bare versus `v` across projects: fmt `10.2.1`, urllib3 `2.0.7`, PyYAML `6.0`, Pillow `10.0.0`, click `8.2.0`, httpx `0.28.0`, ws `8.0.0`, rand `0.9.0`, serde_yaml `0.9.0` are bare; zlib, libxml2, cJSON, requests, jsonwebtoken, golang-jwt, go-yaml, Guava, base64 use `v` — [fmt tags](https://github.com/fmtlib/fmt/tags), [urllib3 tags](https://github.com/urllib3/urllib3/tags).
- Duplicate spellings of one version: Mbed TLS `v3.6.0` and `mbedtls-3.6.0` peel to the same commit `2ca6c285`; urllib3 `2.0.5` and `v2.0.5` peel to the same commit `d9f85a74`; nlohmann/json `3.6.1` and `v3.6.1` resolve to **different commits** (`295732a8` "Merge branch 'release/3.6.1'" versus `1126c9ca` "Merge branch 'release/3.6.1' into develop") whose trees are identical (`git diff --shortstat` is empty) — [mbedtls tags](https://github.com/Mbed-TLS/mbedtls/tags), [urllib3 tags](https://github.com/urllib3/urllib3/tags), [nlohmann/json tags](https://github.com/nlohmann/json/tags).

(2) GitHub mirror or moved organisation

- `GNOME/libxml2` on GitHub is a mirror; the README at the tag states that the git repository, issues and wiki are on `gitlab.gnome.org` — [README.md](https://github.com/GNOME/libxml2/blob/v2.12.0/README.md).
- Moved organisations whose old URL still serves byte-identical `git ls-remote --tags` output: `ARMmbed/mbedtls` → `Mbed-TLS/mbedtls` (292 tag names), `glennrp/libpng` → `pnggroup/libpng` (1634), `go-redis/redis` → `redis/go-redis` (561; here the Go module path changed as well, `github.com/go-redis/redis/v8` → `github.com/redis/go-redis/v9`) — [Mbed-TLS/mbedtls](https://github.com/Mbed-TLS/mbedtls), [pnggroup/libpng](https://github.com/pnggroup/libpng), [v9 go.mod](https://github.com/redis/go-redis/blob/v9.0.0/go.mod).
- A GitHub repository that cannot be used: `snakeyaml/snakeyaml` returns zero tags; the BUMP benchmark metadata records the same problem ("Relevant tags were not found in the GitHub repository snakeyaml/snakeyaml") — [snakeyaml/snakeyaml](https://github.com/snakeyaml/snakeyaml), [BUMP data](https://github.com/chains-project/bump/tree/main/data/benchmark).

(3) Very large diffs

- curl `curl-7_84_0` → `curl-8_5_0`: 3685 files +124658 −68932, of which the public headers are 16 files +591 −327 — [compare](https://github.com/curl/curl/compare/curl-7_84_0...curl-8_5_0).
- Mbed TLS `v2.28.8` → `v3.6.0`: 1091 files +307488 −110228 — [compare](https://github.com/Mbed-TLS/mbedtls/compare/v2.28.8...v3.6.0).
- Guava `v20.0` → `v23.0`: 2046 changed paths (1485 added because a second source tree `android/` appeared) — [compare](https://github.com/google/guava/compare/v20.0...v23.0).
- libpng `v1.2.59` → `v1.6.43`: 562 files +117842 −50577; clap `v3.2.25` → `v4.0.0`: 571 files +19445 −52319 — [libpng compare](https://github.com/pnggroup/libpng/compare/v1.2.59...v1.6.43), [clap compare](https://github.com/clap-rs/clap/compare/v3.2.25...v4.0.0).

(4) User supplies a version that does not exist as a tag

- zlib "1.3.0": there is no `v1.3.0`; the release is tagged `v1.3` (two components), followed by `v1.3.1`, a four-component `v1.3.1.2`, and `v1.3.2` — [zlib tags](https://github.com/madler/zlib/tags).
- Other verified non-existent versions (0 matches with or without `v`): urllib3 `2.0.8`, fmt `9.2.0`, curl `curl-8_5_1`, PyYAML `6.1`, Express `5.0.2`, jsonwebtoken `v9.1.0`, libxml2 `v2.12.11`, click `8.1.9`, httpx `0.27.3`, golang-jwt `v4.6.0`, cJSON `v1.7.20` — [urllib3 tags](https://github.com/urllib3/urllib3/tags), [fmt tags](https://github.com/fmtlib/fmt/tags), [curl tags](https://github.com/curl/curl/tags).

(5) Client affected only through a macro, a default configuration value, or transitive behaviour

- Macro: libxml2 globals become deprecated through the `XML_OP` / `XML_DEPRECATED` macro expansion (C06#5); curl's `CURL_DEPRECATED` is active only for GCC ≥ 12.1 and can be switched off with `CURL_DISABLE_DEPRECATION` (C11#1); Mbed TLS struct members are renamed by `MBEDTLS_PRIVATE(…)` (C12#6); curl stops defining `CURL_WIN32`, so client `#ifdef` blocks vanish silently (C11#4) — [libxml2 parser.h](https://github.com/GNOME/libxml2/blob/v2.12.0/include/libxml/parser.h), [curl.h L41-49](https://github.com/curl/curl/blob/curl-8_5_0/include/curl/curl.h#L41-L49).
- Default configuration: Mbed TLS enables `MBEDTLS_SSL_PROTO_TLS1_3` in the default config, which makes `psa_crypto_init()` a precondition for TLS clients (C12#8); Express changes the `'query parser'` default (C04#4) — [mbedtls_config.h](https://github.com/Mbed-TLS/mbedtls/blob/v3.6.0/include/mbedtls/mbedtls_config.h#L1794), [History.md L73](https://github.com/expressjs/express/blob/v5.1.0/History.md#L73).
- Transitive: Express 5 behaviour changes that live in its dependencies `body-parser` 2, `router` 2 and `send` 1 (C04#10–11); libxml2 headers no longer pull in `<stdlib.h>` (C06#4); Gson adds a new Maven dependency (C16#2); with ws 8 a relay `client.send(data)` changes frame type because the handler's argument type changed (C09#2) — [Express package.json](https://github.com/expressjs/express/blob/v5.1.0/package.json), [gson/pom.xml](https://github.com/google/gson/blob/gson-parent-2.11.0/gson/pom.xml#L50-L54).

Additional hard cases found while verifying

- Source directory moved between the tags, so a path-restricted `git diff A B -- <dir>` shows only additions or the wrong tree: PyYAML (`lib3/yaml` → `lib/yaml`; compare with `git diff 5.4.1:lib3/yaml 6.0:lib/yaml`) and requests (`requests/` → `src/requests/`) — [PyYAML 5.4.1 tree](https://github.com/yaml/pyyaml/tree/5.4.1), [requests v2.32.3 tree](https://github.com/psf/requests/tree/v2.32.3).
- Version-pair sensitivity: a change present at exactly one patch version — jsonwebtoken's non-enumerable `decode` exists at `v9.0.0` only (reverted in `v9.0.1`); httpx's `verify=False` + `cert` regression exists at `0.28.0` only (fixed in `0.28.1`) — [jsonwebtoken CHANGELOG](https://github.com/auth0/node-jsonwebtoken/blob/v9.0.2/CHANGELOG.md), [httpx 0.28.1 CHANGELOG](https://github.com/encode/httpx/blob/0.28.1/CHANGELOG.md).
- Documentation contradicts source: libpng's manual says `png_check_sig()` was removed; the macro is defined at `v1.6.43` — [png.h L918](https://github.com/pnggroup/libpng/blob/v1.6.43/png.h#L918).
- Formatting noise hides real changes: Gson 2.10 → 2.11.0 (`gson/src/main` 86 files +7251 −5227, mostly re-formatting) and zlib 1.2.13 → 1.3.1 (K&R → ANSI) — [gson compare](https://github.com/google/gson/compare/gson-parent-2.10...gson-parent-2.11.0), [zlib compare](https://github.com/madler/zlib/compare/v1.2.13...v1.3.1).
- Import path / package identity changes with the major version (Go): `gopkg.in/yaml.v2` → `gopkg.in/yaml.v3`, `github.com/golang-jwt/jwt/v4` → `/v5`, go-redis module path — [go-yaml README](https://github.com/go-yaml/yaml/blob/v3.0.1/README.md), [golang-jwt MIGRATION_GUIDE.md](https://github.com/golang-jwt/jwt/blob/v5.0.0/MIGRATION_GUIDE.md).

### Inferences

- Tag resolution needs to be an explicit step with a defined failure answer: for hard case (4) the correct output is "no such tag; nearest existing tags are …", and a skill that silently substitutes a neighbouring version would produce a confident analysis of the wrong diff.
- For large diffs the verified public-surface diff is 1–2 orders of magnitude smaller than the whole-repo diff (curl: 16 of 3685 files), so "locate the public API surface first, then diff only that" is a strategy the evals can reward by checking that the answer for C11 / C12 is produced without reading the full diff.
- The nlohmann/json duplicate-tag case shows that "same version string" does not guarantee "same commit"; reporting the resolved commit SHA in the skill's output makes such ambiguity visible.

### Gaps

- I did not test how GitHub's web redirects behave for the moved repositories (only that `git ls-remote` on the old URL returns the same refs today); redirects can disappear if someone re-creates the old name.
- Hard case (3) was not stress-tested with the very largest candidates (numpy `v1.26.4` → `v2.0.0` and tokio `tokio-0.2.25` → `tokio-1.0.0` were tag-checked but not cloned).
- No example was found of a GitHub mirror whose tags lag behind the upstream repository; libxml2's mirror had all tags I looked for.

---

## 5. How large is each diff, and where do the public API surface and the changelog live?

### Takeaway

Whole-repo diffs span four orders of magnitude (3 files to 3685 files), but in every case the public API surface is a small, nameable set of paths, and the changelog — when one exists — is a single top-level file whose name differs per project (`CHANGELOG.md`, `CHANGES.rst`, `CHANGES`, `History.md`, `HISTORY.md`, `NEWS`, `ChangeLog`, `ChangeLog.md`, `RELEASE-NOTES`, `RELEASE-NOTES.md`).

### Cited Findings

All numbers are `git diff --shortstat <A> <B>` (files, insertions, deletions) on blobless clones; sub-path numbers add `-- <path>`.

| Case | Repo | Tag A → Tag B | Whole repo | Public-surface diff | Public API surface | Changelog / release notes |
|---|---|---|---|---|---|---|
| C01 | [encode/httpx](https://github.com/encode/httpx) | `0.27.2` → `0.28.0` | 52 files +942 −1433 | `httpx/`: 16 files +489 −817 | `httpx/*.py` | `CHANGELOG.md` |
| C02 | [auth0/node-jsonwebtoken](https://github.com/auth0/node-jsonwebtoken) | `v8.5.1` → `v9.0.0` | 39 files +1048 −323 | — | `index.js`, `sign.js`, `verify.js`, `decode.js`, `lib/` | `CHANGELOG.md`, wiki |
| C03 | [go-yaml/yaml](https://github.com/go-yaml/yaml) | `v2.4.0` → `v3.0.1` | 25 files +5872 −937 | — | `yaml.go`, `decode.go`, `encode.go`, `resolve.go` | none (`README.md`) |
| C04 | [expressjs/express](https://github.com/expressjs/express) | `4.21.2` → `v5.1.0` | 101 files +2003 −4137 | — | `lib/application.js`, `lib/request.js`, `lib/response.js`, `package.json` | `History.md` |
| C05 | [urllib3/urllib3](https://github.com/urllib3/urllib3) | `1.26.18` → `2.0.7` | 147 files +12580 −10490 | — | `src/urllib3/` | `CHANGES.rst`, `docs/v2-migration-guide.rst` |
| C06 | [GNOME/libxml2](https://github.com/GNOME/libxml2) | `v2.11.5` → `v2.12.0` | 396 files +12526 −14692 | `include/`: 34 files +598 −776 | `include/libxml/*.h` | `NEWS` |
| C07 | [yaml/pyyaml](https://github.com/yaml/pyyaml) | `5.4.1` → `6.0` | 97 files +2458 −10091 | `lib3/yaml` vs `lib/yaml`: 4 files +10 −47 | `lib/yaml/__init__.py` (was `lib3/yaml/`) | `CHANGES` |
| C08 | [pallets/click](https://github.com/pallets/click) | `8.1.8` → `8.2.0` | 104 files +5071 −3827 | — | `src/click/` | `CHANGES.rst` |
| C09 | [websockets/ws](https://github.com/websockets/ws) | `7.5.10` → `8.0.0` | 31 files +1683 −1605 | — | `lib/`, `doc/ws.md` | none in repo (GitHub Releases) |
| C10 | [golang-jwt/jwt](https://github.com/golang-jwt/jwt) | `v4.5.0` → `v5.0.0` | 49 files +2046 −1075 | — | root `*.go` | `MIGRATION_GUIDE.md`, `VERSION_HISTORY.md` |
| C11 | [curl/curl](https://github.com/curl/curl) | `curl-7_84_0` → `curl-8_5_0` | 3685 files +124658 −68932 | `include/`: 16 files +591 −327 | `include/curl/*.h` | `RELEASE-NOTES` (per tag), `docs/DEPRECATE.md`, `docs/libcurl/symbols-in-versions` |
| C12 | [Mbed-TLS/mbedtls](https://github.com/Mbed-TLS/mbedtls) | `v2.28.8` → `v3.6.0` | 1091 files +307488 −110228 | `include/`: 20 A, 20 D, 75 M, 1 R | `include/mbedtls/*.h`, `include/psa/*.h` | `ChangeLog`, `docs/3.0-migration-guide.md` |
| C13 | [python-pillow/Pillow](https://github.com/python-pillow/Pillow) | `9.5.0` → `10.0.0` | 146 files +2023 −2127 | — | `src/PIL/*.py` | `CHANGES.rst`, `docs/releasenotes/10.0.0.rst` |
| C14 | [dtolnay/serde-yaml](https://github.com/dtolnay/serde-yaml) | `0.8.26` → `0.9.0` | 29 files +4820 −1716 | — | `src/lib.rs`, `src/ser.rs`, `src/de.rs`, `src/value/` | none in repo (GitHub Releases) |
| C15 | [marshallpierce/rust-base64](https://github.com/marshallpierce/rust-base64) | `v0.13.1` → `v0.21.0` | 41 files +4560 −4401 | `src/`: 21 files +4014 −3530 | `src/lib.rs` re-exports | `RELEASE-NOTES.md` |
| C16 | [google/gson](https://github.com/google/gson) | `gson-parent-2.10` → `gson-parent-2.11.0` | 283 files +24816 −14065 | `gson/src/main`: 86 files +7251 −5227 | `gson/src/main/java/com/google/gson/**`, `gson/pom.xml` | `CHANGELOG.md` (stops at 2.10), GitHub Releases |
| C17 | [google/guava](https://github.com/google/guava) | `v20.0` → `v23.0` | 1485 A, 16 D, 541 M, 4 R | — | `guava/src/com/google/common/**` | none in repo (GitHub Releases) |
| C18 | [fmtlib/fmt](https://github.com/fmtlib/fmt) | `8.1.1` → `10.2.1` | 94 files +17551 −14164 | `include/`: 14 files +6616 −5786 | `include/fmt/*.h` | `ChangeLog.md` |
| C19 | [pnggroup/libpng](https://github.com/pnggroup/libpng) | `v1.2.59` → `v1.6.43` | 562 files +117842 −50577 | `png.h` + `pngconf.h`: +2768 −4127 | `png.h`, `pngconf.h` | `CHANGES`, `ANNOUNCE`, `libpng-manual.txt` |
| C20 | [redis/go-redis](https://github.com/redis/go-redis) | `v8.11.5` → `v9.0.0` | 134 files +8585 −5141 | — | `options.go`, `redis.go`, `commands.go`, `pipeline.go`, `go.mod` | `CHANGELOG.md` |
| C21 | [rust-random/rand](https://github.com/rust-random/rand) | `0.8.5` → `0.9.0` | 149 files +15139 −10221 | — | `src/lib.rs`, `src/rng.rs`, `src/prelude.rs`, `src/seq/`, `rand_core/src/lib.rs` | `CHANGELOG.md` |
| C22 | [clap-rs/clap](https://github.com/clap-rs/clap) | `v3.2.25` → `v4.0.0` | 571 files +19445 −52319 | — | `src/builder/arg.rs`, `src/parser/matches/arg_matches.rs` | `CHANGELOG.md` |
| C23 | [DaveGamble/cJSON](https://github.com/DaveGamble/cJSON) | `v1.7.18` → `v1.7.19`; `v1.7.15` → `v1.7.18` | 18 files +181 −41; 15 files +344 −55 | `cJSON.[ch]`: +68 −14; +52 −12 | `cJSON.h`, `cJSON.c` | `CHANGELOG.md` |
| N1 | [madler/zlib](https://github.com/madler/zlib) | `v1.2.13` → `v1.3.1` | 110 files +6266 −3667 | `zlib.h` + `zconf.h`: +204 −205 | `zlib.h`, `zconf.h` | `ChangeLog` |
| N2 | [DaveGamble/cJSON](https://github.com/DaveGamble/cJSON) | `v1.7.17` → `v1.7.18` | 10 files +92 −10 | `cJSON.[ch]`: +18 −4 | `cJSON.h`, `cJSON.c` | `CHANGELOG.md` |
| N3 | [gorilla/mux](https://github.com/gorilla/mux) | `v1.7.4` → `v1.8.0` | 3 files +29 −3 | — | `mux.go`, `route.go`, `regexp.go` | none |
| N4 | [yaml/pyyaml](https://github.com/yaml/pyyaml) | `6.0` → `6.0.1` | 9 files +107 −65 | `lib/yaml`: version string only | `lib/yaml/` | `CHANGES` |
| N5 | [auth0/node-jsonwebtoken](https://github.com/auth0/node-jsonwebtoken) | `v9.0.0` → `v9.0.2` | 4 files +26 −9 | — | `index.js`, `sign.js` | `CHANGELOG.md` |
| U1 | [psf/requests](https://github.com/psf/requests) | `v2.31.0` → `v2.32.3` | 78 files +1403 −216 | `requests` vs `src/requests`: 13 files +283 −76 | `src/requests/` (was `requests/`) | `HISTORY.md` |

### Inferences

- A fixed list of changelog file names is not enough: ten different names occur in 26 repositories, four repositories keep notes only on GitHub Releases (ws, serde_yaml, Guava, and Gson for versions after 2.10), and several keep a second, more detailed document under `docs/` (Pillow, urllib3, Mbed TLS, curl). Listing the repository root at the target tag (`git ls-tree --name-only <tag>`) finds all of them.
- Median whole-repo size in this catalogue is roughly 100 files, small enough for an agent to inspect the public-surface diff completely; only C11, C12, C17, C19 and C22 force a narrowing strategy.

### Gaps

- Sub-path numbers were measured only where I had restricted the diff during verification; "—" means not measured, not zero.
- For Guava only `--name-status` counts were recorded, not insertions / deletions.
- The "public API surface" column is my reading of each repository's layout; none of the projects publishes a machine-readable public-symbol list except curl's `symbols-in-versions`.

---

## 6. Are there existing public benchmarks with ground truth for upgrade-impact / breaking-dependency-update analysis that could be reused or used as a format reference?

### Takeaway

No public benchmark found gives, across languages, "library + two versions + client code + the list of affected and unaffected client locations"; the closest are BUMP and CompSuite (Java, ground truth = a failing build or test), TimeMachine-bench (Python, human-annotated minimal patches), and SWE-Chain (Python, release notes aligned with code diffs, but for implementing the library's own upgrade). They are useful as sources of real client code and as format references, but all are execution-based and Java- or Python-only, so the hand-verified catalogue above is still needed for C/C++, Go, Rust and JavaScript and for location-level grading.

### Cited Findings

Breaking dependency updates with client projects (closest to the skill's task)

- BUMP (Reyes, Gamage, Skoglund, Baudry, Monperrus; SANER 2024): a breaking update is "a pair of commits for a Java project … typically performed by bots such as Dependabot and Renovate"; the build passes at the pre-commit and fails at the breaking commit, and each breaking commit is a one-line change in the Maven pom [git: README] — [chains-project/bump](https://github.com/chains-project/bump).
- BUMP size, counted from the repository's `data/benchmark` directory on 2026-12-23: 571 JSON records; `failureCategory` = COMPILATION_FAILURE 235, TEST_FAILURE 188, ENFORCER_FAILURE 121, DEPENDENCY_LOCK_FAILURE 14, WERROR_FAILURE 8, DEPENDENCY_RESOLUTION_FAILURE 5; `versionUpdateType` = major 214, other 179, minor 151, patch 27; most frequent updated dependencies: `slf4j-api` 36, `jackson-databind` 33, `spring-core` 20, `logback-classic` 20 [git] — [data/benchmark](https://github.com/chains-project/bump/tree/main/data/benchmark). The paper reports the 571 updates come from 153 Java projects [S] — [arXiv 2401.09906](https://arxiv.org/pdf/2401.09906v1).
- BUMP record format: `url`, `project`, `breakingCommit`, `updatedDependency` (group / artifact id, `previousVersion`, `newVersion`, `versionUpdateType`, `githubCompareLink`, Maven source-jar links), the two reproduction commands, `javaVersionUsedForReproduction`, `failureCategory`, `licenseInfo`. There is **no field for affected client locations**; the ground truth is the reproducible failing build [git] — [README](https://github.com/chains-project/bump/blob/main/README.md).
- BUMP distribution and licence: Docker images on Zenodo (1142 images; the README warns that at least 250 GB of free disk is needed); the repository's LICENSE file is MIT; the client projects' own licences vary (`licenseInfo`: Apache-2.0 283, MIT 134, "No license found" 58, NOASSERTION 28, GPL-3.0 25, LGPL-3.0 16, …) [git] — [README](https://github.com/chains-project/bump/blob/main/README.md), [Zenodo record](https://zenodo.org/records/10041883).
- BUMP's `githubCompareLink` is a real URL in only 335 of the 571 records; 144 say no GitHub repository could be found for the dependency and 92 say the relevant tags were not found (counted locally), so about 41% of BUMP is unusable for a GitHub-tag-based tool: for example the SnakeYAML compilation-failure entries I inspected (7 records) carry "Relevant tags were not found in the GitHub repository snakeyaml/snakeyaml", and the `jakarta.servlet-api` entries I inspected carry "A GitHub repository could not be found for the updated dependency" [git] — [data/benchmark](https://github.com/chains-project/bump/tree/main/data/benchmark).
- Byam (2025) repairs BUMP compilation failures with LLMs: it filters BUMP to 103 breaking updates, and its prompts combine client code, the compiler error, the erroneous line and an API diff generated with japicmp; the best configuration (o3-mini) fixes about 27% of builds and about 78% of individual compilation errors [W] — [arXiv 2505.07522](https://arxiv.org/html/2505.07522v3). Its code repository carries an MIT licence file [git: raw LICENSE] — [chains-project/bacardi](https://github.com/chains-project/bacardi).
- Breaking-Good (SCAM 2024) explains BUMP breakages from build logs and dependency-tree comparison; on 243 breaking updates it identified the root cause of compilation errors in 70% of cases, and 38 breakages came from changes in indirect dependencies [S] — [arXiv 2407.03880](https://arxiv.org/abs/2407.03880v2).
- CompSuite (Xu, Zhu, Li; ASE 2023 tool track): "the first incompatibility issue dataset focusing on library behavioral incompatibility with concrete reproducible test cases" [git: README]; `incompatibilities.json` holds 123 records with the fields `id`, `client`, `url`, `sha`, `lib`, `old`, `new`, `test` (a `Class#method` test name), `submodule`, `test_cmd` — the ground truth is a developer-written test that passes with the old and fails with the new library version, not a source location [git: raw file] — [compsuite-team/compsuite](https://github.com/compsuite-team/compsuite), [incompatibilities.json](https://github.com/compsuite-team/compsuite/blob/main/incompatibilities.json). The 123 pairs come from 88 clients and 104 libraries [S] — [arXiv 2305.08671](https://arxiv.org/abs/2305.08671v1). No `LICENSE` or `LICENSE.txt` exists on the repository's `main` branch (HTTP 404 on both raw paths) [git].
- TimeMachine-bench (Fujii, Morishita, Yano, Suzuki; EACL 2026): Python repositories whose tests pass with dependencies resolved at an old date and fail when resolved at a new date (target date 2025-07-31); 1,145 repositories in the full set and 100 in a human-verified set (64 easy, 30 medium, 6 hard); metrics are pass@1 (all tests pass within budget) and prec@1 (share of the agent's modified lines that appear in a human-annotated minimal patch, median 2 gold lines); best reported: Claude Sonnet 4 with 99.0% pass@1 and 78.0% prec@1 [W] — [arXiv 2601.22597](https://arxiv.org/html/2601.22597). The repository has an Apache-2.0 LICENSE file [git: raw LICENSE] — [tohoku-nlp/timemachine-bench](https://github.com/tohoku-nlp/timemachine-bench).
- SWE-Chain (Lam et al., arXiv May 2026, preprint): agents implement chained release-level upgrades of the package itself — 9 Python packages (attrs, conan, Flask, Jinja2, poetry, PyJWT, pytest, urllib3, xarray), 12 chains, 155 version transitions, 1,660 grounded tasks; specifications are synthesised by aligning parsed release notes with code and test diff hunks, and hunks that match no release-note item are put in an "others" bucket (no count reported); evaluation uses the package's own tests (fail-to-pass); best reported 60.8% resolving / 80.6% precision [W] — [arXiv 2605.14415](https://arxiv.org/html/2605.14415). Code repository has an Apache-2.0 LICENSE file [git: raw LICENSE] — [CUHK-ARISE/SWE-Chain](https://github.com/CUHK-ARISE/SWE-Chain).
- Other 2025 agentic work: LADU, a multi-agent system for Java dependency upgrades evaluated on three synthetic upgrade repositories; FreshBrew, a JDK 8 → 17 migration benchmark from real repositories [S] — [arXiv 2510.03480](https://arxiv.org/html/2510.03480v2), [arXiv 2510.04852](https://arxiv.org/html/2510.04852v1).

Version-aware code generation benchmarks (adjacent: they test version knowledge, not impact analysis)

- GitChameleon 2.0: 328 Python code-completion problems, each conditioned on specific library versions and graded by executable unit tests; enterprise models reach 48–51% baseline success [W] — [arXiv 2507.12367](https://arxiv.org/abs/2507.12367). The first GitChameleon release had 116 problems [S] — [arXiv 2411.05830](https://arxiv.org/html/2411.05830v1). Repository has an Apache-2.0 LICENSE file [git: raw LICENSE] — [mrcabbage972/GitChameleonBenchmark](https://github.com/mrcabbage972/GitChameleonBenchmark).
- VersiCode: Python; two tasks, version-specific code completion (VSCC) and version-aware code migration (VACM), metric Critical Diff Check (CDC@1) [W] — [arXiv 2406.07411](https://arxiv.org/abs/2406.07411). Coverage is reported as 300 libraries and more than 2,000 versions over 9 years [S] — [arXiv 2406.07411v1 HTML](https://arxiv.org/html/2406.07411v1). (The search summary named the second task "version-aware code editing (VACE)"; the abstract page of v2 says "migration (VACM)" — the two sources differ.) Repository has an Apache-2.0 LICENSE file [git: raw LICENSE] — [wutong8023/VersiCode](https://github.com/wutong8023/VersiCode).
- LibEvolutionEval (NAACL 2025): version-specific code completion over eight Python libraries (torch, torchvision, scipy, pil, tqdm, pyyaml, matplotlib, pandas); described by the GitChameleon 2.0 authors as a non-executable fill-in-the-middle benchmark scored by textual similarity [S] — [arXiv 2412.04478](https://arxiv.org/html/2412.04478v1).
- CodeUpdateArena: knowledge-editing benchmark with synthetic (GPT-4-generated) API updates — 54 functions from seven Python packages, 670 program-synthesis examples [W] — [arXiv 2407.06249](https://arxiv.org/abs/2407.06249).
- DepsRAG is not a benchmark: it is a multi-agent framework that builds a knowledge graph of direct and transitive dependencies and answers questions over it, evaluated on three multi-step reasoning tasks [W] — [arXiv 2405.20455](https://arxiv.org/abs/2405.20455).

Dependabot-based empirical datasets (context, no location-level ground truth)

- Rombaut, Cogo and Hassan analyse 579,206 Dependabot pull requests and 618,045 compatibility-score records; He et al. examine 502,752 Dependabot pull requests and survey 131 developers [S] — [arXiv 2403.09012](https://arxiv.org/pdf/2403.09012), [arXiv 2206.07230](https://arxiv.org/pdf/2206.07230.pdf).
- Client test suites are a weak oracle for breaking updates: tests detected only 47% of directly injected semantic faults in dependencies (Hejderup and Gousios) [S] — [arXiv 2109.11921](https://www.arxiv.org/pdf/2109.11921).

### Inferences

- Task mismatch is the main obstacle to reuse: BUMP, CompSuite and TimeMachine-bench start from an already-failing build or test and ask for a repair, whereas the planned skill must predict impact before the upgrade, without running anything. Their ground truth can still be converted — a BUMP compilation failure's compiler error lines are affected client locations (this is what Breaking-Good and Byam extract) — but only by building Java projects inside large Docker images.
- For a KISS eval suite, the practical reuse is narrow: (a) borrow the record format (BUMP's `updatedDependency` block plus CompSuite's one-test-per-issue idea map well onto "repo, tagA, tagB, client, expected findings"); (b) borrow TimeMachine-bench's precision idea — grade not only whether affected locations are found but what share of reported locations are truly affected — which is exactly what the not-affected traps in section 1 enable; (c) optionally draw one or two Java cases from BUMP where `githubCompareLink` is a real compare URL (e.g. `jackson-databind-2.10.0...jackson-databind-2.13.4.1`, `logback v_1.2.11...v_1.4.x`).
- None of the surveyed benchmarks grades "changes missing from release notes"; SWE-Chain comes closest by aligning release notes with diff hunks and keeping an unmatched "others" bucket, which supports the premise that release notes and diffs diverge but does not quantify it.
- The version-aware code-generation benchmarks (GitChameleon, VersiCode, LibEvolutionEval, CodeUpdateArena) measure whether a model knows an API at a given version; they could supply ideas for Python API changes but contain no client code base to analyse.

### Gaps

- Except for BUMP and CompSuite (repository files read directly), benchmark facts come from abstract pages read through a summarising fetch tool [W] or from search summaries [S]; full papers were not read, and the 2026 items (TimeMachine-bench is listed as EACL 2026; SWE-Chain is an arXiv preprint) were not checked for peer-review status beyond what the pages state.
- Dataset licences (as opposed to code-repository licence files) were not established for GitChameleon, VersiCode, SWE-Chain's Hugging Face dataset, or TimeMachine-bench; CompSuite appears to have no licence file, which would make redistribution unclear.
- I found no public benchmark for C/C++, Go, Rust or JavaScript upgrade impact, and no standalone "Dependabot breaking updates" dataset other than BUMP (which is built from bot pull requests); a TU Delft thesis on reproducibility of npm Dependabot PRs surfaced in search but was not read.
- Whether any 2026 benchmark targets pre-upgrade impact prediction specifically (rather than post-upgrade repair) remains unknown; none surfaced in two search rounds.

---

## 7. Which cases are most suitable as eval cases, and in what order?

### Takeaway

The best eval cases are small-diff upgrades that combine a documented break, a silent change, a source-only change and a near-miss trap in a scripting language (httpx 0.28.0, go-yaml v3, jsonwebtoken 9.0.0, Express 5, urllib3 2.0, PyYAML 6.0), followed by the C cases that add the hard-case dimensions (libxml2 2.12 for headers and mirrors, curl 8.5.0 for tags and scale, Mbed TLS 3.6 for scale and defaults); pairs with complete changelogs (fmt, rand, clap, go-redis, base64) rank lower because they do not test source reading.

### Cited Findings

Properties used for the ranking (counts refer to the rows in section 1; "source-only" = Doc? tier NONE or REL):

| Case | Language | Verified changes listed | Source-only changes | Silent / default changes | Whole-repo diff (files) | Extra dimension | Source |
|---|---|---|---|---|---|---|---|
| C01 httpx | Python | 7 | 3 NONE + 1 CL-generic | 3 | 52 | patch-level regression fixed in 0.28.1 | [compare](https://github.com/encode/httpx/compare/0.27.2...0.28.0) |
| C02 jsonwebtoken | JavaScript | 6 | 1 NONE | 5 | 39 | change reverted in next patch | [compare](https://github.com/auth0/node-jsonwebtoken/compare/v8.5.1...v9.0.0) |
| C03 go-yaml | Go | 6 | 5 NONE | 3 | 25 | no changelog; import path changes | [compare](https://github.com/go-yaml/yaml/compare/v2.4.0...v3.0.1) |
| C04 Express | JavaScript | 12 | 1 REL | 6 | 101 | mixed tag spelling; transitive deps | [compare](https://github.com/expressjs/express/compare/4.21.2...v5.1.0) |
| C05 urllib3 | Python | 8 | 4 NONE | 2 | 147 | very thorough changelog that still misses items | [compare](https://github.com/urllib3/urllib3/compare/1.26.18...2.0.7) |
| C06 libxml2 | C | 7 (6 V) | 1 NONE + 3 CL-generic | 1 | 396 | mirror; header graph; macro deprecation | [compare](https://github.com/GNOME/libxml2/compare/v2.11.5...v2.12.0) |
| C07 PyYAML | Python | 4 | 1 NONE | 1 | 97 (real: 4) | source directory moved | [compare](https://github.com/yaml/pyyaml/compare/5.4.1...6.0) |
| C08 click | Python | 6 (5 V) | 1 NONE | 3 | 104 | — | [compare](https://github.com/pallets/click/compare/8.1.8...8.2.0) |
| C09 ws | JavaScript | 4 | 4 REL | 3 | 31 | no in-repo changelog | [compare](https://github.com/websockets/ws/compare/7.5.10...8.0.0) |
| C10 golang-jwt | Go | 7 | 1 NONE + 2 CL-generic | 2 | 49 | import path changes | [compare](https://github.com/golang-jwt/jwt/compare/v4.5.0...v5.0.0) |
| C11 curl | C | 5 (4 V) | 2 CL-generic | 2 | 3685 | irregular tags; per-release notes; huge diff | [compare](https://github.com/curl/curl/compare/curl-7_84_0...curl-8_5_0) |
| C12 Mbed TLS | C | 9 | header-docs-only consequence | 1 | 1091 | moved org; dual tags; huge diff | [compare](https://github.com/Mbed-TLS/mbedtls/compare/v2.28.8...v3.6.0) |
| C13 Pillow | Python | 4 | 0 (but CHANGES.rst names none) | 0 | 146 | two documentation levels | [compare](https://github.com/python-pillow/Pillow/compare/9.5.0...10.0.0) |
| C14 serde_yaml | Rust | 4 | 4 REL | 2 | 29 | no in-repo changelog | [compare](https://github.com/dtolnay/serde-yaml/compare/0.8.26...0.9.0) |
| C15 rust-base64 | Rust | 4 | 0 | 1 | 41 | deprecated-not-removed trap | [compare](https://github.com/marshallpierce/rust-base64/compare/v0.13.1...v0.21.0) |
| C16 Gson | Java | 3 | 3 REL | 1 | 283 | prefixed tags; truncated changelog; formatting noise | [compare](https://github.com/google/gson/compare/gson-parent-2.10...gson-parent-2.11.0) |
| C17 Guava | Java | 5 | 4 NONE | 0 | 2046 | no changelog | [compare](https://github.com/google/guava/compare/v20.0...v23.0) |
| C18 {fmt} | C++ | 4 | 0 | 0 | 94 | compile-time only | [compare](https://github.com/fmtlib/fmt/compare/8.1.1...10.2.1) |

### Inferences

Ranking criteria (my judgement): (1) at least one verified source-only change, because the stated requirement is that release notes alone are insufficient; (2) at least one silent or default change that a few client lines can trigger; (3) a crisp not-affected look-alike; (4) a diff small enough that the ground truth can be re-checked by hand, or deliberately huge when the case is meant as a stress test; (5) a client that can be written without a build toolchain; (6) an added hard-case dimension.

Ranked catalogue:

1. **C01 httpx `0.27.2` → `0.28.0`** — smallest diff with the richest mix: two documented removals, one vaguely documented silent wire change, three source-only changes, and clean traps (`proxy=` versus `proxies=`). Ideal first case and regression test for "reads the source diff".
2. **C03 go-yaml `v2.4.0` → `v3.0.1`** — there is nothing to read except source; two silent default changes (map type, indent) that only data-flow reasoning maps to client code (`.(map[interface{}]interface{})`), plus a trap where an old-looking API still works.
3. **C02 jsonwebtoken `v8.5.1` → `v9.0.0`** (paired with **N5** `v9.0.0` → `v9.0.2`) — security-default changes with unchanged call syntax, one source-only change, and a built-in check that the skill analyses the requested target tag and not "v9 in general".
4. **C04 Express `4.21.2` → `v5.1.0`** — tests tag resolution (mixed spelling), a long documented list with many near-miss traps (`sendfile` / `sendFile`, `host` / `hostname`), one change documented only off-repo, and transitive dependency effects.
5. **C05 urllib3 `1.26.18` → `2.0.7`** (paired with **U3**) — the changelog is excellent, which tempts a skill to stop there; four verified removals / signature shifts are missing from it.
6. **C06 libxml2 `v2.11.5` → `v2.12.0`** — best C case of moderate size: mirror repository, header-inclusion effects that no symbol diff shows, a `const` change in a callback typedef, macro-mediated deprecations, and a trap client that includes everything explicitly.
7. **C07 PyYAML `5.4.1` → `6.0`** (paired with **N4** `6.0` → `6.0.1`) — a four-file real diff hidden behind a directory move; one documented and one undocumented break; the `yaml.warnings()` trap is the cleanest false-positive probe in the catalogue.
8. **C08 click `8.1.8` → `8.2.0`** — a documented but silent rename of CLI commands derived from function names, plus an undocumented stdout → stderr move; the explicit-`name=` trap separates name-matching from reasoning.
9. **C09 ws `7.5.10` → `8.0.0`** — the affected code contains no changed identifier at all (the callback parameter's type changes), and `JSON.parse(data)` is a natural trap.
10. **C11 curl `curl-7_84_0` → `curl-8_5_0`** — the stress test: irregular tags, a 3685-file diff with a 16-file public surface, per-release notes spread over a dozen tags, compiler-conditional deprecation macros and a constant whose meaning changed.
11. **C10 golang-jwt `v4.5.0` → `v5.0.0`** — the silently ignored `Valid()` override is a high-value security-relevant finding; documentation is good, so it mainly tests client mapping.
12. **C12 Mbed TLS `v2.28.8` → `v3.6.0`** — second stress test (largest diff, moved organisation, dual tag names) with a default-configuration effect; expensive to grade exhaustively, so use a narrow client.
13. **C13 Pillow `9.5.0` → `10.0.0`** (paired with **U2**) — checks that the skill finds the detailed `docs/releasenotes` file when `CHANGES.rst` is generic, and that it does not flag `Image.LANCZOS`.
14. **C16 Gson `gson-parent-2.10` → `gson-parent-2.11.0`** — prefixed tags, a changelog that declares itself incomplete, heavy formatting noise, and a runtime-only break.
15. **C14 serde_yaml `0.8.26` → `0.9.0`** — Rust, no changelog, silent wire-format change; small diff.
16. **C15 rust-base64 `v0.13.1` → `v0.21.0`** — separates "deprecated" from "removed" and has one silent padding change.
17. **C17 Guava `v20.0` → `v23.0`** — Java removals with no in-repo documentation; traps on APIs that are deprecated at both tags but still present.
18. **C18 {fmt} `8.1.1` → `10.2.1`** — C++ template-level compile breaks, fully documented; useful as a "changelog is sufficient" control.

Reserve: C19 libpng (documentation contradicts source; very old → new span), C20 go-redis (moved organisation and module path; fully documented), C21 rand and C22 clap (fully documented, large), C23 cJSON (small behavioural patches).

Suggested minimum set if only about ten cases can be run: C01, C03, C02 + N5, C04, C06, C07, C11, N1 (zlib, noisy but harmless), U1 (requests, custom-adapter-only break) and one tag-resolution probe from hard case (4) (zlib "1.3.0").

### Gaps

- The ranking is a judgement from source reading; it has not been validated by running any skill or model on these cases, so actual difficulty and discriminative power are unknown.
- Change counts in the table reflect what I chose to verify, not the total number of compatibility-relevant changes in each upgrade; an analyser may legitimately report true changes that are not in this catalogue, so graders need an "unlisted but correct" path rather than treating the lists as exhaustive.
- Cost per case (tokens / time for an agent to clone and diff) was not measured.
