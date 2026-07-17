<!-- >>> Tokengram (auto-managed) — token-saving search guidance >>> -->
## Tokengram — efficient code search

This project is indexed by Tokengram (a semantic code index). To minimise
token usage when exploring or understanding code:

- **Prefer the `search_code` MCP tool first** for "where is X implemented",
  "how does Y work", or any concept/behaviour search — it returns only the
  relevant snippets instead of whole files.
- Use `Grep` for exact strings/symbols you already know; use `search_code`
  for conceptual "where/how/what handles…" questions.
- When opening a large file, use `Read` with a `limit` (and `offset`) to
  page through it rather than reading the whole file at once.
- Avoid dumping whole files through the shell (`cat`, `sed`, `Get-Content`,
  `type`) — that bypasses the index. Use `search_code` or a bounded `Read`.

These are guidelines, not hard rules — if a tool is genuinely the right
choice for the task, use it.

Think and respond in the same language the user writes their task in.
Code, commands, file names, and technical terms may stay in their
original form.
<!-- <<< Tokengram (auto-managed) <<< -->
