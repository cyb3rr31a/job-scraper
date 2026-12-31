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

## Sources

### remotive
- Type: API (JSON)
- Endpoint: https://remotive.com/api/remote-jobs (`category=data`)
- Auth: none
- Terms URL: https://remotive.com/api-documentation (legal notice returned inside every API response)
- Rate limit / allowed frequency: at most about 4 requests a day. We use a 6 hour minimum gap.
- Attribution required: yes. Link to the Remotive job URL and name Remotive as the source.
- Redistribution restrictions: do not submit Remotive jobs to third-party sites (Jooble, Google Jobs, LinkedIn, and so on). Personal dashboard use with attribution is the intended use.
- Notes: jobs are delayed 24 hours. `category=data` may miss AI roles filed under software development. Revisit in Task 7.
- Status: verified (2025, from the API response legal notice)
