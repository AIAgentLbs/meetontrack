# MeetOnTrack 0.1.50 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Preparation files: the AI now finds the script, memo and question sections
  by meaning, not only by an exact heading such as "Шпаргалка ведущего"
  (MEETONTRACK-267). It reads the headings once per file revision, a day
  ahead, and keeps the answer. If the AI is unavailable, headings are matched
  as whole words, so a "Скрипт" section is found and "Транскрипт" is not.

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.49](windows-v0.1.49.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.49, use the Install button. Otherwise finish the call and close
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

Application source: `0754cffe7f690fff184deb11e2dbf4120098a909`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 49166984588](https://github.com/AIAgentLbs/meetontrack/actions/runs/49166984588),
`managed.zip` SHA-256 `0a75836f5bc136ed2f902aac65f5a21d97684384f3d7a6c711b26c6a796e47c7`).
ZIP SHA-256: `39dd2dccaf35d98752154590142ffaa11df187be6fc8e6775165e6b5caa95533`.
The integrated package version is 0.1.50 (`0.1.50-windows-beta.1`); its
independently versioned native component retains 0.6.6. The web update
checker compares integrated versions.

## Limits

Unsigned technical beta; keep SmartScreen and antivirus enabled. Real-device
audio, permissions, headphone reconnects and installed tray acceptance are not
claimed for this release; the changes are proven by tests. Test a short call
and inspect both sides before relying on a long recording. Memos and fact
checks come from the AI you chose; open the source before relying on them.
Local PDF/Office extraction and optional screen OCR dependencies are not
included. Speaker labels may need correction.
