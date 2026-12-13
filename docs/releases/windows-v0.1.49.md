# MeetOnTrack 0.1.49 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Script tab (MEETONTRACK-265). The memo now carries a word-for-word script
  for the call. On a pitch you do most of the talking and the script holds the
  whole talk; on a sales, discovery or intro call your lines stay short so the
  other side talks. Your own script from a preparation file ("Шпаргалка
  ведущего", "Скрипт звонка", "Talk track") shows there too. Each step is
  checked against your microphone with the live transcript delay and marked
  said, partly said, skipped or next. A past call shows what was said.
- Memo on the call screen (MEETONTRACK-266). Memo opens from the call screen
  next to Script, Transcript and Board. The goal comes first, your bold text
  and headings stay, questions and risks are set apart, dates, figures and
  names stand out, and long paragraphs fold to their first sentence. Home and
  Preparation show the memo the same way.
- The teleprompter switch moved into the Script tab.
- Reports name people, not "microphone" or "Собеседник 1" (MEETONTRACK-261),
  and names come from the call window and the invite, not from guesses in the
  speech (MEETONTRACK-262).
- Settings: your name, filled once from your Google mail names and editable
  (MEETONTRACK-246).
- The call screen fits a 400 px wide window without sideways scrolling.

Known: with an API-key provider chosen, the recorder's own tasks (the meeting
summary and speaker names) still say they are unavailable on Windows
(MEETONTRACK-259). A cloud transcription that times out fails instead of
falling back to this computer (MEETONTRACK-260).

Everything from [windows-v0.1.48](windows-v0.1.48.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.48, use the Install button. Otherwise finish the call and close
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

Application source: `271cacafd013b797b4bb024d55ee366c720ad119`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 49153540906](https://github.com/AIAgentLbs/meetontrack/actions/runs/49153540906),
`managed.zip` SHA-256 `b88182caee7809a458e0290729c2228dfae5b8d4f14d7a6bf691f510e840f03e`).
ZIP SHA-256: `2c6d7d602cdffcb3d06044872bc0c7d376a14b4e4f3412c0cb2e959b05359725`.
The integrated package version is 0.1.49 (`0.1.49-windows-beta.1`); its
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
