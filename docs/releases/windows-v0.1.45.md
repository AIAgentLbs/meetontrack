# MeetOnTrack 0.1.45 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

- The CRM note finds its record by itself in more calls (MEETONTRACK-204). A
  Zoom call in the browser gives the app no call link; when another event ran
  at the same time (a long block in the calendar), the app dropped the guest.
  An event with no other guest no longer counts as a call with someone, the
  event the call's memo is bound to wins, and the guest's e-mail is used. A
  link to a CRM deal, person or company written in the memo or in an internal
  calendar event next to the call ("[внутр.] ...", marked free) chooses the
  record. Calls from before this update that were waiting for you to choose a
  record are matched again once, by themselves; only a single clear match is
  written, otherwise they keep waiting.
- The call's outcome goes into the client's folder in your knowledge base
  (MEETONTRACK-242). When the call's memo or its calendar notes name the
  client's hub (a path such as "clients/acme/PROFILE.md" or a GitLab/GitHub
  link to it) inside a repository the app knows, a file
  "<date>-call.md" with the summary, decisions, commitments, open questions
  and next steps is written next to the hub, and the hub gets a link to it.
  In a git repository only those two files are committed; they are pushed
  when the branch has an upstream and you have no other unsaved tracked
  changes there. Calls of the last 14 days are written once after the update.

Everything from [windows-v0.1.44](windows-v0.1.44.md) is included. The Capture
recorder is the same build as in 0.1.43 and 0.1.44 (see Build identity).

On 0.1.26 to 0.1.44, use the Install button. Otherwise finish the call and close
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

Application source: `499d1b77acc2e0af90fc41eeb52653cd74bdf2e3`.
Native recorder: built from this repository's `windows/` at `f6e1b9c`, unchanged up to the source
([windows-candidate run 48103528085](https://github.com/AIAgentLbs/meetontrack/actions/runs/48103528085),
`managed.zip` SHA-256 `aaa07448d99e7d46f6af1e50cd6f20a251bb4aed8bbf4654b3167c5c33b1ddfe`).
ZIP SHA-256: `505b57dd9b1d93303f65f849f9c6cbee66522b1f7a04ca7a2f698540558a3913`.
The integrated package version is 0.1.45 (`0.1.45-windows-beta.1`); its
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
