# MeetOnTrack by AI Agent Labs

Bot-free live meeting intelligence for macOS and Windows. MeetOnTrack captures
your microphone and system audio, can keep a live transcript on your computer, and lets
an AI tool you already have check what is being said against the Git
repositories and documents you already have locally.

> Technical beta. macOS 15+ on Apple Silicon or Windows 11 24H2+ on x64.
> Cloud transcription sends audio to the speech provider you choose.
> AI analysis can send dialogue and repository excerpts to your chosen AI.
> Usage follows that tool's account, plan and policy.

## Install

Project page: [English](https://meetontrack.com/) ·
[Русский](https://meetontrack.com/ru/).
The command currently installs the checked, pinned **v0.1.54** package, not
unreleased features from `main`. It requires Apple Silicon, macOS 15+, no separate Python or Apple SDK. AI is optional; you choose the tool and model once, for every task. Google Chrome
(or Microsoft Edge or Chromium) makes the PDF reports. Without one, email and
Telegram use HTML. Drive waits for a PDF. Quit Capture before reinstalling.

v0.1.54 is one app: the Swift app with its Python and web payload inside, and a
source/hash manifest. It is signed with a self-signed MeetOnTrack certificate that stays the same across releases, not notarized; update notifications are included. See [release notes](docs/releases/v0.1.54.md) for scope and gates.

```sh
curl -fsSL https://meetontrack.com/install.sh | bash
```

For Windows, see [Install on Windows](INSTALL.md#windows).

On Mac, MeetOnTrack carries its own Python and web assistant, runs the
local service itself and shows the assistant in its own window. The installer
opens the app and then checks that the service is ready. On first launch confirm the
interface language (preselected from your Mac: Russian for a Russian Mac,
English otherwise), approve **Microphone** and **Screen & System Audio
Recording** and finish model setup. No second terminal command is needed.
Reopen the assistant anytime with **Open MeetOnTrack assistant** at the top of
the recorder window or in its menu-bar menu.
See [INSTALL.md](INSTALL.md) for dependencies, first-run permissions, manual
updates and troubleshooting. From 0.1.26 an **Install** button
installs new releases in-app.

## What it does

- uses the AI tool or API and model you choose in Getting started.
  Effort and speed options depend on the model. The teleprompter can use
  a different effort level. A task the chosen model cannot do is shown
  unavailable with the reason, and nothing else is
  affected: screenshots are analysed only when the model accepts images, and
  Git repository search needs Codex or Claude Code (Ollama cannot read
  repositories). Antigravity runs with its own strict settings (no files, no
  commands): no repository search or screenshots. The Windows recorder cannot
  use Antigravity or API keys for meeting summaries or speaker names.
  Recording and local transcription work without any AI tool.
- captures meetings without adding a bot to Zoom or Google Meet;
- updates a local near-live transcript with speaker separation where available;
- on Mac, shows an English translation next to speech detected as neither
  Russian nor English when AI is available.
- searches selected local Git checkouts (up to 15 by default).
- surfaces facts, contradictions, history, risks, commitments, decisions and
  useful questions with file and commit provenance;
- saves manual notes with meeting timecodes, chat, links, services and frames;
- answers questions across all past meetings with numbered sources that open
  the meeting they came from (Past calls › Ask across all meetings);
- optionally lets Claude Code, Codex, Cursor and other AI apps on the Mac read
  meetings through a local MCP server (Settings › AI apps, off by default,
  read-only); its tools and quality score are listed on
  [Glama](https://glama.ai/mcp/servers/AIAgentLbs/meetontrack);
- optionally saves each meeting as a Markdown file in a folder you choose, such
  as an Obsidian vault or a synced Dropbox or Google Drive folder (Settings ›
  Markdown copy, off by default, never overwrites files it did not write);
- produces local HTML/PDF meeting reports; optional Google Drive, email and
  Telegram delivery is retried after transient failures, and the UI shows
  recent unsent email reports. Email can include the PDF even if Drive fails.

After a call, choose **Review this call** on the results screen or in Past
calls. Pick a checklist or write your own. Your chosen AI reads the steps,
transcript and chat. Each step scores 0 (missed), 1 (partly) or 2 (done).
If a quote for a 1 or 2 cannot be traced to one spoken line, the score is marked
**Not proven**. Review promises or change a score with a reason. Reviews
and corrections stay on this computer and out of reports, exports and
Cloud sync.

## Privacy model

The web server binds only to `127.0.0.1`. Transcript snapshots and reports
are stored under `~/.local/share/meeting-copilot`. Mac recordings default to
`~/Recordings`. The Mac recorder discards audio after successful transcription
by default. A fresh Windows install keeps audio in
`%USERPROFILE%\.local\share\meeting-copilot\recordings`.
Settings and repository manifests are stored under `~/.config/meeting-copilot`. The
installer neither uploads repositories nor runs `git pull`, `fetch`, `clone`,
`checkout`, `reset`, `clean`, `commit` or `push`.
Language detection runs on the Mac. Translation sends only the relevant text
fragments to your chosen AI. Summaries and speaker naming can send the
transcript, meeting title and participants. Image analysis can send screenshots.
Fact checks can search the web for a statement and fetch cited pages.

If you enable MeetOnTrack Cloud sync, calls ending after you enable it can
upload the report, title, transcript, screenshots and retained audio.
Split recordings omit audio. Your own memo or calendar event naming a
[knowledge hub](docs/INTEGRATIONS.md#knowledge-hub-call-outcome-in-your-notes)
can trigger a commit and push. See [report delivery](docs/DELIVERY.md).

## Repository layout

Repository scope: end-user application software, installers/updates, tests and
user documentation. The website [meetontrack.com](https://meetontrack.com/),
analytics, SEO, comparisons and marketing are maintained in a separate website
repository. See `AGENTS.md` for the boundary.

- `capture/` — native macOS audio capture and transcription application.
- `windows/` — native Windows recorder (C#/.NET, derived from Amanu); built and
  accepted by `.github/workflows/windows-candidate.yml`.
- `copilot/` — loopback-only UI, repository search and meeting archive.
- `docs/` — application documentation, verification records and release notes.
- `install.sh` — idempotent macOS installer.
- `scripts/windows/install.ps1` — Windows installer used by packaging and CI.

Website pages, comparison/SEO research and analytics live only in the website
repository. The website keeps its published installer snapshot; application
installer development stays here.

## Development

```sh
python3 copilot/web/server.py --self-test
swift build -c release --package-path capture
```

The Windows recorder uses the SDK pinned in [global.json](windows/global.json).

```powershell
cd windows
dotnet test tests/Amanu.Core.Tests/Amanu.Core.Tests.csproj -c Release
dotnet publish src/Amanu.App/Amanu.App.csproj -c Release -r win-x64 --self-contained true -o ../managed
```

The AppKit UI test suite additionally requires a logged-in macOS GUI session.
Building the native app requires the macOS 26 SDK; the resulting app keeps a
macOS 15 deployment target.

The release package is built with `scripts/package-release.sh`. Never commit
recordings, transcripts, OAuth profiles, delivery credentials or repository
manifests.

## License

MIT. See [LICENSE](LICENSE), [capture/THIRD-PARTY-NOTICES.md](capture/THIRD-PARTY-NOTICES.md)
and, for the Windows recorder, [windows/LICENSE](windows/LICENSE) and
[windows/THIRD-PARTY-NOTICES.md](windows/THIRD-PARTY-NOTICES.md).
