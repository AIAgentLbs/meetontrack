# MeetOnTrack 0.1.47 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- More AI providers, with your own API key (MEETONTRACK-7): OpenAI,
  Anthropic, Google Gemini, DeepSeek, Kimi (Moonshot AI), Grok (xAI), Mistral,
  Qwen (Alibaba Cloud), GLM (Z.ai), MiniMax, Groq and OpenRouter (hundreds of
  models). Choose one in Getting started, paste the key, and its models are read
  from the provider with that key. The key is kept in the system's secure
  storage (Keychain on Mac, DPAPI on Windows), never in the settings file.
  These providers do not search the web or read your connected repositories.
- On Windows the newest Codex is used (MEETONTRACK-250). An old `codex` first
  on PATH (an npm install) hid the Codex app's own CLI, so the model list showed
  only old models. Every copy on PATH and the Codex app's CLI are now compared,
  and the newest wins.
- Fixes from a user's production report (MEETONTRACK-253): on Windows a file
  briefly held by the search indexer or an antivirus no longer loses an
  analysis pass; one malformed line in the final transcript is skipped instead
  of dropping the whole transcript; on Windows the Google sources hint points
  to the app's own Google sign-in, not to gws. New docs/INTEGRATIONS.md: the
  after-call hook, the knowledge hub rules and the MCP tools.

Known: with one of the new API-key providers chosen, the recorder's own tasks
(the meeting summary and speaker names) say they are unavailable; the rest works
(MEETONTRACK-252).

Everything from [windows-v0.1.46](windows-v0.1.46.md) is included. The Capture
recorder is the same build as in 0.1.43 to 0.1.46 (see Build identity).

On 0.1.26 to 0.1.46, use the Install button. Otherwise finish the call and close
Capture before installing or updating:

```powershell
irm https://meetontrack.com/install.ps1 | iex
```

Version 0.1.10 and 0.1.11 do not show this update in the app: the project's
GitHub address changed, and those versions reject release pages at the new
address. Run the command above once. Version 0.1.12 and later check the new
address.

Recordings, model data and settings live outside the versioned app directory.
The installer verifies the package checksum. Nothing installs by itself: the
Install button or the command above starts it.

## Build identity

Application source: `d269b388589af5c438dc7f41be98f10c34edca5d`.
Native recorder: built from this repository's `windows/` at `f6e1b9c`, unchanged up to the source
([windows-candidate run 48103528085](https://github.com/AIAgentLbs/meetontrack/actions/runs/48103528085),
`managed.zip` SHA-256 `aaa07448d99e7d46f6af1e50cd6f20a251bb4aed8bbf4654b3167c5c33b1ddfe`).
ZIP SHA-256: `199a6dfb20f60a3be8662348b546b22e17a6a7bf9f2ddb3b112bf8443fdc8372`.
The integrated package version is 0.1.47 (`0.1.47-windows-beta.1`); its
independently versioned native component retains 0.6.6. The web update
checker compares integrated versions.

## Limits

Unsigned technical beta; keep SmartScreen and antivirus enabled. Real-device
audio, permissions, headphone reconnects and installed tray acceptance are not
claimed for this release. The Codex choice was checked on a real Windows machine; the other changes by tests. Test a short call and inspect both sides before relying on a
long recording. Memos and fact checks come from the AI you chose; open the
source before relying on them. Local PDF/Office extraction and optional screen
OCR dependencies are not included. Speaker labels may need correction.
