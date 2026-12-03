# Privacy

Meeting Copilot is local-first. The UI listens on the loopback interface only.
Product-usage statistics are not collected or sent. There is no telemetry
switch, installation tracking identifier, event queue or usage-reporting sender.
Audio files, repository manifests and generated reports stay on the Mac unless
the user explicitly configures external delivery. AI features use the AI tool
(Codex, Claude Code or a local Ollama) and model the user chose once in
Getting started; every AI task uses that one choice, and nothing is sent to an
AI tool before a choice is made. Transcript text, OCR excerpts and
connected-source excerpts may be sent to the chosen tool for chat and automatic
analysis, and a screenshot is sent to it for screenshot relevance only when the
chosen model accepts images. A local Ollama model keeps that data
on the computer; Codex and Claude Code send it to their cloud service under
the user's own account.

For live English translation, macOS detects the transcript language locally.
Only transcript text detected as neither Russian nor English is sent to the
tool chosen for live translation; raw audio is not sent by this feature. The
original text remains available beside the English translation.

AI apps on this computer (Claude Code, Codex, Cursor and others) can read
meetings, transcripts and summaries through MeetOnTrack's local MCP server only
after the user turns on Settings › AI apps; it is off by default and read-only.
Such an app may send what it reads to its own online model. The switch is a
consent setting, not an access control: the local web API it uses has no
per-app authentication yet, so any program running under the same user account
can already reach it.

Settings › Markdown copy (off by default) writes each meeting's summary, notes
and transcript as a Markdown file into the folder the user picks. If that folder
is synced by Dropbox, Google Drive, iCloud or Obsidian Sync, those services then
receive the meeting text under their own terms. MeetOnTrack never deletes these
files; removing a meeting from MeetOnTrack does not remove its copy.

Repository access is read-only by product design. Meeting Copilot records paths,
current branches, HEAD revisions and working-tree status; it does not change or
synchronize repositories.

Before sharing logs or bug reports, remove transcripts, screenshots, participant
details, repository paths and configuration files. Never publish files from
`~/.config/meeting-copilot` or `~/.local/share/meeting-copilot`.
