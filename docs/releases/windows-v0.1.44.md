# MeetOnTrack 0.1.44 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- The report email's subject now says who the call was with, what it was
  about in a few words, and when: for example "Анна Смирнова · Обсудили пилот
  для склада · 08.12.2026 13:39 · MeetOnTrack". The window title ("Claude Code")
  no longer stands in for the call. The message body opens with the call's
  details (С кем, О чем, Когда, Длительность, Окно звонка, ID встречи), then the
  summary and next steps, so the message is easy to find and identify. The
  Telegram message starts with the same line (MEETONTRACK-241).

Everything from [windows-v0.1.43](windows-v0.1.43.md) is included. The Capture
recorder is the same build as in 0.1.43 (see Build identity).

On 0.1.26 to 0.1.43, use the Install button. Otherwise finish the call and close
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

Application source: `f3d7ba8e89ad264e37bc9139bc27186e4db88862`.
Native recorder: built from this repository's `windows/` at `f6e1b9c`, unchanged up to the source
([windows-candidate run 48103528085](https://github.com/AIAgentLbs/meetontrack/actions/runs/48103528085),
`managed.zip` SHA-256 `aaa07448d99e7d46f6af1e50cd6f20a251bb4aed8bbf4654b3167c5c33b1ddfe`).
ZIP SHA-256: `06da19bc08e5924db49365ab1ddb89d9852824b096eaa80e01cb9c78ae6d7de5`.
The integrated package version is 0.1.44 (`0.1.44-windows-beta.1`); its
independently versioned native component retains 0.6.6. The web update
checker compares integrated versions.

## Limits

Unsigned technical beta; keep SmartScreen and antivirus enabled. Real-device
audio, permissions, headphone reconnects and installed tray acceptance are not
claimed for this release. This release's changes were checked by tests, not on a real
Windows machine. Test a short call and inspect both sides before relying on a
long recording. Memos and fact checks come from the AI you chose; open the
source before relying on them. Local PDF/Office extraction and optional screen
OCR dependencies are not included. Speaker labels may need correction.
