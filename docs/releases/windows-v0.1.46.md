# MeetOnTrack 0.1.46 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- Every screen scrolls in a small or medium window (MEETONTRACK-249). Home
  was cut off below the first screen at any window size, so later memos and
  their buttons could not be reached. In Past calls the delivery block took
  the space of the call list, and at about 600 px of window height the list
  disappeared. In a narrow window the bottom of the board could not be
  scrolled to. Home now scrolls under the bar, delivery takes at most a third
  of the height and scrolls inside itself, the call list and the call keep at
  least 420 px (below that Past calls scrolls as a whole), and the narrow
  board scrolls. Checked on six window sizes from 1440x900 to 700x520.
- The report e-mail shows the call's time in your time zone (MEETONTRACK-243).
  The subject and the header gave UTC while the report itself gave local time.
- A call whose client folder was not found is checked again every hour for 14
  days (MEETONTRACK-242). Right after an update the calendar may not answer
  yet, or the folder link is added to the calendar event later: the outcome is
  then still written to the client's hub, not skipped for good.

Everything from [windows-v0.1.45](windows-v0.1.45.md) is included. The Capture
recorder is the same build as in 0.1.43 to 0.1.45 (see Build identity).

On 0.1.26 to 0.1.45, use the Install button. Otherwise finish the call and close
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

Application source: `8face5f80c14147ece3894168db0682d023df9b6`.
Native recorder: built from this repository's `windows/` at `f6e1b9c`, unchanged up to the source
([windows-candidate run 48103528085](https://github.com/AIAgentLbs/meetontrack/actions/runs/48103528085),
`managed.zip` SHA-256 `aaa07448d99e7d46f6af1e50cd6f20a251bb4aed8bbf4654b3167c5c33b1ddfe`).
ZIP SHA-256: `7b8aa83a9739bab30dd450166e08e95be769165ca77df0e018f060659f6e5d6e`.
The integrated package version is 0.1.46 (`0.1.46-windows-beta.1`); its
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
