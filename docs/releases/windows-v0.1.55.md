# MeetOnTrack 0.1.55 for Windows

Technical beta for Windows 11 24H2+, x64. Capture, .NET, Python and the web UI
are included; no compiler or SDK is required.

Recorder
- With an API-key provider chosen, the meeting summary and speaker names now
  work: the recorder asks the local app, so the key stays there
  (MEETONTRACK-259).
- A cloud transcription that times out is done on this computer when it has a
  speech model (MEETONTRACK-260).
- A failed final transcript is tried again by the running recorder
  (MEETONTRACK-190).
- Setup is shorter and reminds you to tell people on the call that you record.

During the call
- Hints start in the first minute, and the memo prepared for the calendar event
  is attached by the time of the event (MEETONTRACK-195).
- A fact check looks for the answer in the next minutes of the call before it
  says the question was not answered (MEETONTRACK-248).

After the call
- Talks and webinars: the summary gives the main points and the questions, and
  names the main speaker (MEETONTRACK-247).
- A product named on a call gets a link to its official site; words read from
  the screen no longer become links (MEETONTRACK-196).
- Send again after an edit updates the same CRM note, and a failed delivery is
  tried again after one minute (MEETONTRACK-180).
- A failed Drive upload says why (MEETONTRACK-300), and Send now works on a
  report you held for more than three days (MEETONTRACK-178).
- Home: the full memo opens in its own window with its own scroll
  (MEETONTRACK-205).

Privacy
- Codex started by MeetOnTrack no longer sees the apps connected to your
  ChatGPT account (MEETONTRACK-307).
- Only your own calendar events and memos decide which client's file a call goes
  to, and a report you held back is not written there (MEETONTRACK-306).
- Other websites can no longer read from the app's local server
  (MEETONTRACK-309).

Everything from [windows-v0.1.54](windows-v0.1.54.md) is included. The Capture
recorder is rebuilt from this revision (see Build identity).

On 0.1.26 to 0.1.54, use the Install button. Otherwise finish the call and close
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

Application source: `4fe212cfdfd5821eed3f4ce18b54f97ff90d5752`.
Native recorder: built from this repository's `windows/` at the same revision
([windows-candidate run 52943526615](https://github.com/AIAgentLbs/meetontrack/actions/runs/52943526615),
`managed.zip` SHA-256 `1f1e25065f101741b1dca2ceb1ea9bb0896705c1e2c234abcb3d2e757fbc63ba`).
ZIP SHA-256: `38b0459176cdf1725d090c3b9a7473479abed1d1c536f68124230acf4c3e8789`.
The integrated package version is 0.1.55 (`0.1.55-windows-beta.1`); its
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
