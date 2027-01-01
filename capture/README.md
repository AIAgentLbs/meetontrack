# MeetOnTrack Capture

Native macOS capture and transcription component for MeetOnTrack by
AI Agent Labs. It captures microphone and system audio without joining the
meeting as a bot and publishes an atomic local transcript snapshot for the
loopback-only copilot UI.

## Build

Build from `capture/` with Swift 6 and the macOS 26 SDK. The deployment
target is macOS 15. `make app` also needs CMake.

```sh
swift test
make app
```

The application bundle is written to `.build/MeetingCopilotCapture.app`.

### Command Line Tools 6.3.2 without Xcode (MEETONTRACK-21)

With only the Command Line Tools selected (`xcode-select -p` prints
`/Library/Developer/CommandLineTools`, Swift 6.3.2), `swift build --build-tests`
and `swift test` fail before any test runs: FluidAudio's C++ wrapper stops at
`fatal error: 'cmath' file not found`, and the test targets cannot find the
`Testing` framework or, at run time, `lib_TestingInterop.dylib`. The toolchain
does not add its own C++ headers and developer framework paths. Pass them for
this one process instead of changing the system SDK or installing another
toolchain:

```sh
CLT=/Library/Developer/CommandLineTools
SDK="$(xcrun --show-sdk-path)"
swift test \
  -Xcxx -isystem -Xcxx "$SDK/usr/include/c++/v1" \
  -Xswiftc -F -Xswiftc "$CLT/Library/Developer/Frameworks" \
  -Xlinker "-F$CLT/Library/Developer/Frameworks" \
  -Xlinker -rpath -Xlinker "$CLT/Library/Developer/Frameworks" \
  -Xlinker -rpath -Xlinker "$CLT/Library/Developer/usr/lib"
```

The [language check](../scripts/check-language-switching.sh) adds the same flags automatically when
the Command Line Tools are selected. With full Xcode selected they are not
needed.
Microphone and Screen & System Audio Recording permissions are granted by the
user in macOS System Settings.

## Data

The live transcript is written to:

`~/.local/share/meeting-copilot/meeting-copilot-live.json`

The snapshot contains text and timestamps, not audio or credentials, and is
created with user-only permissions.

## Configuration reference

Settings are stored in `~/.config/meeting-copilot/config.json`. In the assistant,
Getting started saves the AI choice in `ai.choice` and the speech engine, model
and language in `stt.choice`.

- Automatic capture: `auto_record.enabled`, `auto_record.mic_activity`,
  `auto_record.calendar`, `auto_record.start_delay_seconds`,
  `auto_record.stop_delay_seconds`, `auto_record.min_duration_seconds`,
  `auto_record.silence_stop_seconds`, `auto_record.max_duration_minutes`,
  `auto_record.apps`, `auto_record.ignore_apps`.
- Audio/storage: `system_audio`, `system_audio_clock`, `mic_voice_processing`,
  `offline_echo_cancellation`, `keep_audio`, `recordings_dir`.
- Recognition: `transcription.enabled`, `live_transcription.enabled`,
  `transcript_echo_filter`, `transcription.assemblyai.api_key_path`.
- Summaries: `summary.enabled`, `summary.language`.
  Legacy key paths are `summary.api_key_path` and `summary.openai_api_key_path`.
- Context and speakers: `calendar`, `calendar_provider`,
  `speaker_names.enabled`, `speaker_names.call_window` (off by default), `user_name`.
- Interface/behavior: `interface_language`, `dock_icon`, `menu_bar_icon`,
  `window`, `on_stop`.

Short automatic recordings use a 300-second minimum by default; intentional
manual recordings are preserved. Interface language is confirmed on first
launch, preselected Russian for a Russian Mac and English otherwise, and is
separate from speech/summary language. The recorder
itself does not collect or send product-usage statistics.
