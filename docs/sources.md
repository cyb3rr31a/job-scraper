# Source register

A source may be set to `enabled: true` in `config/sources.yml` only after its entry here is complete.

## Template

```
### <name>
- Type: API | RSS | board | HTML
- Endpoint:
- Auth: none | key | registered app name
- Terms URL:            (date reviewed:)
- robots.txt allows?:   (HTML sources)
- Rate limit / allowed frequency:
- Attribution required:
- Redistribution restrictions:
- Notes:
- Status: verified | pending | blocked
```

## How runs work (all sources)

One run = one extractor invocation, possibly many pages. Each page is saved unchanged as
`raw/<source>/<run_id>-pNNN.<ext>` with a `.meta.json` sidecar; `<run_id>.run.json` is written last.
- No manifest: the run failed part-way. Its pages count as observations only.
- Manifest with `complete: false`: the run hit `max_pages`. Observations only.
- Manifest with `complete: true`: only these runs can count a job as missing.

Secrets (`${ENV_VAR}` placeholders) are resolved at send time and never written to files or the database.

## Sources

### remotive
- Type: API (JSON), one request per run
- Endpoint: https://remotive.com/api/remote-jobs (no filter, all categories)
- Auth: none
- Terms URL: https://remotive.com/api-documentation (legal notice returned inside every API response)
- Rate limit / allowed frequency: at most about 4 requests a day. We use a 6 hour minimum gap.
- Attribution required: yes. Link to the Remotive job URL and name Remotive as the source.
- Redistribution restrictions: do not submit Remotive jobs to third-party sites (Jooble, Google Jobs, LinkedIn, and so on). Personal dashboard use with attribution is the intended use.
- Notes: jobs are delayed 24 hours. We dropped `category=data` in Task 7: the first fetch returned 9 jobs, none of them data or AI roles. Role filtering happens in dbt.
- Status: verified

### jobicy
- Type: API (JSON), cursor pagination (`nextCursor`), 100 jobs per page
- Endpoint: https://jobicy.com/api/jobs?count=100
- Auth: none (an optional paid key returns direct ATS links; not used)
- Terms URL: https://jobicy.com/jobs-rss-feed, section "Fair use" (reviewed 2027-01-01)
- Rate limit / allowed frequency: 30 requests/second per IP. Docs: a few passes a day, at most hourly, and not at minute 00. We run once a day.
- Attribution required: yes. Credit Jobicy and keep apply links pointing to the Jobicy listing URL.
- Redistribution restrictions: none beyond attribution. Storing and caching allowed; closed jobs must be marked unavailable.
- Notes: the feed only holds jobs published in the last 7 days, so a job leaving it may still be open.
  Closure therefore comes from the status endpoint (`jobicy_status`) or the expiry date, never from missed runs
  (`status_check_sources` in dbt_project.yml). First run (2027-01-01): 18 pages, 1,744 jobs, 15.3 MB, ~10% data/AI.
- Status: verified

### jobicy_status
- Type: API (JSON), one request per batch of up to 100 ids
- Endpoint: https://jobicy.com/api/jobs/status?ids=...
- Auth: none. Free.
- Rate limit / allowed frequency: shares the 30 requests/second quota. Docs: run status sync hourly or less often.
- Notes: checks Jobicy jobs not seen in the feed for 24 hours and not already confirmed closed (extract/jobicy_status.py).
  Only `closed` closes a job; `unknown` does not.
- Status: verified

### himalayas
- Type: API (JSON), search pages of 20, `page=1,2,...` until an empty page (short pages don't mean the end)
- Endpoint: https://himalayas.app/jobs/api/search?country=KE&sort=recent&q=<query>
- Auth: none (a free key gives 60/min and 10,000/day; not used yet)
- Terms URL: https://himalayas.app/terms#api (reviewed 2027-01-01)
- Rate limit / allowed frequency: lower without a key (not published). We pause 2 seconds between pages and run every 6 hours.
- Attribution required: yes. Use `applicationLink`, unchanged, for every apply button, and show a visible link to Himalayas.
- Redistribution restrictions: show jobs only on sites you operate; do not pass them on to other boards, aggregators, Google Jobs or LinkedIn. Remove jobs once they expire.
- Notes: `country=KE` alone returned 2,064 jobs (104 pages), so we search 5 data/AI queries within Kenya.
  The first run needed more than 25 pages, so max_pages is now 40. Jobs whose timezone restrictions exclude
  UTC+3 get the location "Timezones exclude UTC+3", which makes their eligibility `unknown`.
  Himalayas offers `ai_training=hide` to drop AI-training gig work (annotation, RLHF); not applied, pending a decision.
- Status: verified

### remoteok
- Type: API (JSON array), one request per run
- Endpoint: https://remoteok.com/api
- Auth: none
- Terms URL: legal notice returned as the first element of every API response (reviewed 2027-01-01)
- Rate limit / allowed frequency: not stated. We run every 6 hours.
- Attribution required: yes. Link back (followed, not nofollow) to the Remote OK job URL and mention Remote OK by name. Do not use the Remote OK logo.
- Redistribution restrictions: none stated beyond attribution.
- Notes: the first array element is the legal notice, not a job. Salaries of 0 mean "not given".
- Status: verified

### weworkremotely
- Type: RSS (XML), one request per run
- Endpoint: https://weworkremotely.com/remote-jobs.rss
- Auth: none
- Terms URL: none found (/terms and /terms-of-service return 404 on 2027-01-01)
- robots.txt allows?: yes, `/` is allowed; only account, admin and apply pages are disallowed
- Rate limit / allowed frequency: not stated
- Attribution required: unknown
- Notes: item fields confirmed against the real feed (100 items, 0.9 MB). Parser tested on a sample.
- Status: pending. Disabled until you decide whether robots.txt alone is enough.

### reliefweb
- Type: API (JSON), offset pagination
- Endpoint: https://api.reliefweb.int/v2/jobs?appname=${RELIEFWEB_APPNAME}&filter[field]=country.name&filter[value]=Kenya
- Auth: an approved `appname`, requested with the form linked from https://apidoc.reliefweb.int/ and approved by email
- Terms URL: ReliefWeb Terms & Conditions (linked from https://apidoc.reliefweb.int/)
- Notes: staging follows the documented `{"data": [{"id", "fields"}]}` shape and is NOT verified against a real response.
  Check `stg_reliefweb` against the first real fetch.
- Status: pending. Disabled until RELIEFWEB_APPNAME is set in .env.

### Company boards: greenhouse, lever, ashby
- Type: API (JSON), one request per company per run
- Endpoints:
  - Greenhouse: https://boards-api.greenhouse.io/v1/boards/{slug}/jobs?content=true
  - Lever: https://api.lever.co/v0/postings/{slug}?mode=json
  - Ashby: https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true
- Auth: none. These are the public, read-only feeds employers use for their own careers pages.
- Docs: https://docs.greenhouse.io/job-board.html, https://github.com/lever/postings-api,
  https://developers.ashbyhq.com/docs/public-job-posting-api (reviewed 2027-01-01)
- Rate limit / allowed frequency: no published read limit (Lever only limits application POSTs).
  We fetch each board once a day and pause 2 seconds between boards.
- Attribution required: link to the employer's own posting (we keep absolute_url / hostedUrl / jobUrl).
- Company list: dbt_project/seeds/company_boards.csv (platform, slug, company, enabled, note).
  Each row becomes its own source, <platform>_<slug>, with its own runs and lifecycle, so a broken
  slug fails only that company. Run all boards of a platform with `python -m extract.run greenhouse`.
- Notes: fields of all three confirmed against real responses on 2027-01-01. Greenhouse descriptions
  arrive HTML-escaped. Boards are large: Anthropic 11.2 MB, OpenAI 15.1 MB, all 18 boards ~49 MB per day.
  Probe of candidate slugs (2027-01-01): 14 of 22 Greenhouse and 16 of 18 Ashby slugs exist; no Lever
  candidate had remote data/AI roles, so the Lever row is disabled but the code path is tested.
- Status: verified

### jooble
- Type: API (JSON), POST with the page number in the body
- Endpoint: https://ke.jooble.org/api/${JOOBLE_API_KEY}
- Auth: a per-country key; Kenya's comes from ke.jooble.org/api/about
- Terms URL: https://help.jooble.org/en/support/solutions/articles/60001448238-rest-api-documentation (reviewed 2027-01-01)
- Rate limit / allowed frequency: 100 requests a day per key. We use at most 5 pages x 4 runs = 20.
- Notes: staging follows the documented example response and is NOT verified against a real Kenya response.
  The key is part of the URL: it is redacted from error messages and never written to files.
- Status: pending. Disabled until JOOBLE_API_KEY is set in .env.
