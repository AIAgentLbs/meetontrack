import Foundation

/// Optional user config at ~/.config/meeting-copilot/config.json:
///
///     {
///       "recordings_dir": "~/Recordings",
///       "transcription": {
///         "enabled": true,
///         "engine": "auto",
///         "cloud": "assemblyai",
///         "language": "ru",
///         "assemblyai": { "api_key_path": "~/.config/meeting-copilot/keys/assemblyai" }
///       },
///       "mic_voice_processing": false,
///       "keep_audio": false,
///       "calendar": true,
///       "auto_record": { "enabled": true, "mic_activity": true, "calendar": false },
///       "summary": { "enabled": true, "language": "ru" },
///       "ai": { "choice": { "provider", "model", "effort", "speed" } },
///       "on_stop": "my-hook"
///     }
///
/// Resolution order for the recordings root: --out flag > config file >
/// ~/Recordings. `on_stop` is a shell command spawned with the session
/// directory as its argument — after the transcript, the names and the
/// summary are written, or right after recording when transcription is
/// disabled.
enum Config {
    static let path = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".config/meeting-copilot/config.json")

    static let defaultRoot = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent("Recordings", isDirectory: true)

    /// The configured recordings root, or nil if no config file / no key.
    static func recordingsDir() -> URL? {
        guard let dir = load()?["recordings_dir"] as? String, !dir.isEmpty else { return nil }
        return URL(fileURLWithPath: (dir as NSString).expandingTildeInPath, isDirectory: true)
    }

    /// Shell command to spawn once a session is finished — transcript, names
    /// and summary — or right after recording, if transcription is disabled.
    static func onStop() -> String? {
        guard let cmd = load()?["on_stop"] as? String, !cmd.isEmpty else { return nil }
        return cmd
    }

    /// Whether finished recordings are transcribed automatically. Default on.
    static func transcriptionEnabled() -> Bool {
        transcription()?["enabled"] as? Bool ?? true
    }

    /// Whether a meeting should feed the optional local streaming model while
    /// it is being recorded. This is deliberately opt-in: recording and the
    /// canonical post-meeting transcript do not depend on the extra model.
    ///
    /// The streaming model is local-only, so on a Mac without local models the
    /// answer is no whatever the config says — read here rather than at every
    /// call site, because a stored `true` from a migrated config is otherwise
    /// indistinguishable from a switch the person just flipped.
    static func liveTranscriptionEnabled() -> Bool {
        liveTranscriptionEnabled(in: load())
    }

    static func liveTranscriptionEnabled(in json: [String: Any]?) -> Bool {
        guard Platform.supportsLocalModels else { return false }
        let settings = json?["live_transcription"] as? [String: Any]
        return settings?["enabled"] as? Bool ?? false
    }

    /// meetingcopilot's own key drawer: one directory, mode 0700, one file per
    /// service, mode 0600.
    ///
    /// Keys used to be written to the shared locations — ~/.config/assemblyai,
    /// ~/.config/anthropic, ~/.config/openai — which several unrelated tools
    /// read and write. That is how a working AssemblyAI key became two bytes
    /// one evening and every meeting after it failed with HTTP 401. What meetingcopilot
    /// writes now belongs to meetingcopilot; what other tools keep is still *read*, so
    /// nobody has to paste a key twice.
    static let keysDir = FileManager.default.homeDirectoryForCurrentUser
        .appendingPathComponent(".config/meeting-copilot/keys", isDirectory: true)

    static let assemblyAIKeyPath = keysDir.appendingPathComponent("assemblyai")
    static let openAIKeyPath = keysDir.appendingPathComponent("openai")
    static let anthropicKeyPath = keysDir.appendingPathComponent("anthropic")

    /// Where the rest of a machine's toolchain tends to keep the same secret.
    /// Read-only as far as meetingcopilot is concerned.
    ///
    /// Two filenames each, because both are in the wild: `token` is what the
    /// CLIs write, `api_key` is what people write by hand — and a key sitting
    /// in the second one while the window says "no key yet" is a person being
    /// asked to paste something they already have.
    static let assemblyAISharedKeyPaths = sharedKeyPaths("assemblyai")
    static let openAISharedKeyPaths = sharedKeyPaths("openai")
    static let anthropicSharedKeyPaths = sharedKeyPaths("anthropic")

    private static func sharedKeyPaths(_ service: String) -> [URL] {
        let home = FileManager.default.homeDirectoryForCurrentUser
        return ["token", "api_key"].map {
            home.appendingPathComponent(".config/\(service)/\($0)")
        }
    }

    /// The first of `paths` that holds something.
    private static func secret(atAnyOf paths: [URL]) -> String? {
        for path in paths {
            if let found = secret(at: path) { return found }
        }
        return nil
    }

    static func secret(at path: URL) -> String? {
        guard let contents = try? String(contentsOf: path, encoding: .utf8),
              !contents.trimmed.isEmpty
        else { return nil }
        return contents.trimmed
    }

    /// AssemblyAI key, in order: ASSEMBLYAI_API_KEY, an inline `api_key` in the
    /// config, a token file named by `api_key_path`, meetingcopilot's own key file, and
    /// finally the shared one this machine may already have.
    static func assemblyAIKey() -> String? {
        if let env = ProcessInfo.processInfo.environment["ASSEMBLYAI_API_KEY"],
           !env.trimmed.isEmpty {
            return env.trimmed
        }
        if let inline = assemblyAI()?["api_key"] as? String, !inline.trimmed.isEmpty {
            return inline.trimmed
        }
        if let configured = (assemblyAI()?["api_key_path"] as? String)
            .map({ URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath) }) {
            return secret(at: configured)
        }
        return secret(at: assemblyAIKeyPath) ?? secret(atAnyOf: assemblyAISharedKeyPaths)
    }

    private static func assemblyAI() -> [String: Any]? {
        transcription()?["assemblyai"] as? [String: Any]
    }

    private static func transcription() -> [String: Any]? {
        load()?["transcription"] as? [String: Any]
    }

    /// Apple voice processing (acoustic echo cancellation) on the mic, so
    /// speaker playback doesn't bleed into the mic track and get transcribed
    /// as "me".
    ///
    /// Off by default. VoiceProcessingIO is a duplex call route rather than an
    /// input-only effect: enabling it interrupts and attenuates what the person
    /// hears for the whole recording. Raw capture leaves playback untouched;
    /// per-track and multichannel transcription remove speaker echo later.
    /// Set true only when capture-time cancellation matters more than playback.
    static func micVoiceProcessing() -> Bool {
        micVoiceProcessing(in: load())
    }

    /// The same decision against supplied JSON, so an absent key's behavior is
    /// testable without reading or rewriting the person's real config file.
    static func micVoiceProcessing(in config: [String: Any]?) -> Bool {
        config?["mic_voice_processing"] as? Bool ?? false
    }

    /// Whether the transcript merge drops mic segments that duplicate
    /// overlapping system speech — the echo of a meeting played through the
    /// speakers into a raw mic. Costs nothing when there's no echo. Set false
    /// to keep every segment from both tracks. Runs on per-track and
    /// multichannel transcripts; a mixed transcript has no duplicate segment.
    static func transcriptEchoFilter() -> Bool {
        load()?["transcript_echo_filter"] as? Bool ?? true
    }

    /// Clean a derived microphone file before ASR without opening a playback
    /// device. Originals and the user's live call audio are never processed.
    static func offlineEchoCancellation() -> Bool {
        load()?["offline_echo_cancellation"] as? Bool ?? true
    }

    // MARK: - speaker names

    static func readCallWindow(in config: [String: Any]? = load()) -> Bool {
        (config?["speaker_names"] as? [String: Any])?["call_window"] as? Bool ?? false
    }

    /// What to call the person doing the recording, instead of "me".
    ///
    /// Unset falls back to the machine's account name, but only when that
    /// reads as a person's name — see `SpeakerNamer.personName`.
    static func userName() -> String? {
        guard let name = load()?["user_name"] as? String, !name.trimmed.isEmpty else {
            return nil
        }
        return name.trimmed
    }

    /// Putting real names to the transcript's mechanical speaker labels.
    /// Which AI does it is the person's one choice, `ai.choice` (see
    /// `AIChoice`); the old `backend` and `model` keys here are read only by
    /// the web app's one-time migration.
    struct SpeakerNamesSettings {
        var enabled = true
    }

    static func speakerNames() -> SpeakerNamesSettings {
        var settings = SpeakerNamesSettings()
        guard let json = load()?["speaker_names"] as? [String: Any] else { return settings }
        if let v = json["enabled"] as? Bool { settings.enabled = v }
        return settings
    }

    // MARK: - auto-record

    /// When and how meetingcopilot starts recording by itself.
    ///
    /// The defaults encode one asymmetry: a missed meeting costs a click, an
    /// unwanted recording costs privacy and disk. So starting takes sustained
    /// evidence (a known call app holding the mic for `startDelay`), stopping
    /// takes only `stopDelay`, short auto-recordings are thrown away entirely,
    /// and two independent backstops — silence and a hard cap — end a session
    /// no matter what the mic says.
    struct AutoRecordSettings {
        var enabled = true
        var micActivity = true
        var calendar = false
        /// How long a call app must hold the mic before this is a meeting.
        var startDelay: TimeInterval = 12
        /// How long nobody may hold the mic before the meeting is over.
        ///
        /// Short, because the condition is already strong: the call app has
        /// let go of the microphone *and* the far end has made no sound. A
        /// minute and a half of that used to be tacked onto the end of every
        /// recording for nothing.
        ///
        /// Not shorter than this, though. The mic is sampled once per
        /// `AutoRecordController.tick` and any held sample clears the idle
        /// clock, so 15 means four clean samples in a row — a whole tick of
        /// margin over the two that anything below 10 would come down to.
        /// The gap when a call app rebuilds its input unit (a device change
        /// mid-call) is a second or two, nowhere near that; an app that closes
        /// the input for longer would still fool this, and nobody has measured
        /// one.
        var stopDelay: TimeInterval = 15
        /// Auto-recordings shorter than this are deleted, not transcribed.
        var minDuration: TimeInterval = 300
        /// Hard ceiling on any auto-recording.
        var maxDuration: TimeInterval = 300 * 60
        /// Silence on *both* tracks for this long ends the session regardless
        /// of who holds the mic. The backstop that would have caught
        /// mygranola's overnight 15-hour run.
        var silenceStop: TimeInterval = 5 * 60
        /// Bundle-id prefixes that count as a call. Empty means any process.
        var callApps: [String] = MicActivityMonitor.defaultCallApps
        /// Extra bundle ids / process names to never count.
        var ignoreApps: [String] = []
    }

    static func autoRecord() -> AutoRecordSettings {
        var settings = AutoRecordSettings()
        guard let json = load()?["auto_record"] as? [String: Any] else { return settings }

        if let v = json["enabled"] as? Bool { settings.enabled = v }
        if let v = json["mic_activity"] as? Bool { settings.micActivity = v }
        if let v = json["calendar"] as? Bool { settings.calendar = v }
        if let v = json["start_delay_seconds"] as? Double { settings.startDelay = v }
        if let v = json["stop_delay_seconds"] as? Double { settings.stopDelay = v }
        if let v = json["min_duration_seconds"] as? Double { settings.minDuration = v }
        if let v = json["max_duration_minutes"] as? Double { settings.maxDuration = v * 60 }
        if let v = json["silence_stop_seconds"] as? Double { settings.silenceStop = v }
        // An explicit empty list is meaningful here ("count any app"), so this
        // reads presence rather than non-emptiness.
        if let v = json["apps"] as? [String] { settings.callApps = v }
        if let v = json["ignore_apps"] as? [String] { settings.ignoreApps = v }
        return settings
    }

    /// Whose audio lands on the far-end track: `app` (default) records only
    /// the call app's output, `all` records everything the Mac plays.
    ///
    /// `app` is better on both counts that matter. The transcript stops
    /// collecting music and notification dings, and — the reason this exists —
    /// "the far end has gone quiet" starts meaning the call ended rather than
    /// "nothing at all is playing on this machine". With `all`, a video opened
    /// after a meeting kept a recording alive for ten extra minutes
    /// (2026.08.18). Falls back to everything when the call app can't be
    /// identified: recording too much is a small wrong, recording nothing is
    /// the wrong that loses the meeting.
    static func systemAudioScope() -> String {
        load()?["system_audio"] as? String ?? "app"
    }

    /// What clocks the far-end tap's device (MEETONTRACK-89): "output", the
    /// speakers, so it runs for the whole call; "tap", the setup before 0.1.41,
    /// kept to compare the two on a real call.
    static func systemAudioClock() -> String {
        load()?["system_audio_clock"] as? String == "tap" ? "tap" : "output"
    }

    /// Read the calendar to name sessions after the meeting they belong to.
    ///
    /// Separate from `auto_record.calendar`, which is about *starting* a
    /// recording from a calendar event. Naming is the cheaper, more broadly
    /// useful half: it costs the same one-time permission prompt but doesn't
    /// depend on your calendar being an accurate description of what you're
    /// actually doing.
    static func useCalendar() -> Bool {
        load()?["calendar"] as? Bool ?? true
    }

    /// Which EventKit calendar source may provide meeting context. `google`
    /// deliberately excludes iCloud and local calendars; `all` preserves the
    /// upstream behaviour for users who explicitly choose it.
    static func calendarProvider() -> String {
        let configured = load()?["calendar_provider"] as? String ?? "all"
        return configured == "google" ? "google" : "all"
    }

    /// Show meetingcopilot in the Dock (and in ⌘-Tab) rather than running as a
    /// menu-bar-only accessory. On by default: the menu bar hides its status
    /// item when it runs out of room, and a recorder whose only indicator can
    /// silently disappear is a recorder you can't trust.
    static func dockIcon() -> Bool {
        load()?["dock_icon"] as? Bool ?? true
    }

    /// Show meetingcopilot's feather in the menu bar, with the clock beside it while a
    /// meeting is being recorded. On by default, and it may be turned off
    /// together with the Dock icon: with neither, meetingcopilot is a program with no
    /// icon anywhere, and the way back to its window is to open MeetingCopilot again —
    /// from Spotlight or from Applications, which reaches the copy already
    /// running rather than starting a second one.
    static func menuBarIcon() -> Bool {
        load()?["menu_bar_icon"] as? Bool ?? true
    }

    /// Open the status window at launch. Off for anyone who'd rather start
    /// from the Dock icon each time.
    static func showWindowAtLaunch() -> Bool {
        load()?["window"] as? Bool ?? true
    }

    /// What language meetingcopilot's own windows are written in: `auto` (default,
    /// meaning the Mac's own languages decide), `en` or `ru`.
    ///
    /// Named at length rather than as `language`, because two settings called
    /// language already exist and answer different questions —
    /// `transcription.language` is what meetings are held in and
    /// `summary.language` is what summaries are written in. A bare `language`
    /// in this file would read as a third member of that family instead of as
    /// the one setting here that is about meetingcopilot's own words. See
    /// `InterfaceLanguage`.
    static func interfaceLanguage() -> String? {
        guard let value = load()?["interface_language"] as? String, !value.isEmpty else {
            return nil
        }
        return value
    }

    /// Whether the audio outlives the transcript it was recorded for.
    ///
    /// Off by default, and that is a real trade rather than a tidy-up: a
    /// meeting is about a gigabyte an hour, and once it has been written down
    /// almost nobody plays it back. What it costs is the only cure for a bad
    /// transcript — a wrong language, a worse engine, a name the model got
    /// backwards — because re-transcribing needs the audio and nothing else
    /// can reconstruct it. Turn it on and the two temporary PCM tracks become
    /// one compact stereo M4A: mic on the left, system audio on the right.
    ///
    /// Only ever applies to a session that got its transcript. A session that
    /// failed keeps its audio whatever this says — that recording is the only
    /// copy of the meeting, and the next attempt is all it has.
    static func keepAudio() -> Bool {
        load()?["keep_audio"] as? Bool ?? false
    }

    // MARK: - summary

    /// Post-transcript summarization: whether, and in what language. Which AI
    /// writes it is the person's one choice, `ai.choice` (see `AIChoice`),
    /// never a default here.
    struct SummarySettings {
        var enabled = true
        /// Language for the summary itself; the transcript's own language is
        /// whatever was spoken. nil means "same language as the meeting".
        var language: String?
        var apiKeyPath: URL?

        /// Whether summaries are written at all. A legacy `backend: none` was
        /// migrated once to `enabled: false`, so the switch alone decides.
        var writesSummaries: Bool { enabled }
    }

    static func summary() -> SummarySettings {
        migrateLegacyAIChoices()  // a legacy `backend: none` becomes `enabled: false` before it is read
        var settings = SummarySettings()
        guard let json = load()?["summary"] as? [String: Any] else { return settings }

        if let v = json["enabled"] as? Bool { settings.enabled = v }
        if let v = json["language"] as? String, !v.isEmpty { settings.language = v }
        if let v = json["api_key_path"] as? String, !v.isEmpty {
            settings.apiKeyPath = URL(fileURLWithPath: (v as NSString).expandingTildeInPath)
        }
        return settings
    }

    /// OpenAI key, in order: OPENAI_API_KEY, a token file named by
    /// `summary.openai_api_key_path`, meetingcopilot's own key file, then the shared one.
    static func openAIKey() -> String? {
        if let env = ProcessInfo.processInfo.environment["OPENAI_API_KEY"],
           !env.trimmed.isEmpty {
            return env.trimmed
        }
        if let configured = (summaryJSON()?["openai_api_key_path"] as? String)
            .map({ URL(fileURLWithPath: ($0 as NSString).expandingTildeInPath) }) {
            return secret(at: configured)
        }
        return secret(at: openAIKeyPath) ?? secret(atAnyOf: openAISharedKeyPaths)
    }

    private static func summaryJSON() -> [String: Any]? {
        load()?["summary"] as? [String: Any]
    }

    /// Anthropic key, in order: ANTHROPIC_API_KEY, a token file named by
    /// `summary.api_key_path`, meetingcopilot's own key file, then the shared one.
    static func anthropicKey() -> String? {
        if let env = ProcessInfo.processInfo.environment["ANTHROPIC_API_KEY"],
           !env.trimmed.isEmpty {
            return env.trimmed
        }
        if let configured = summary().apiKeyPath { return secret(at: configured) }
        return secret(at: anthropicKeyPath) ?? secret(atAnyOf: anthropicSharedKeyPaths)
    }

    /// Parse the config file for running. A malformed config is reported on
    /// stderr rather than silently ignored — recordings landing in an
    /// unexpected place is worse than a warning — and the defaults apply until
    /// it is fixed. Saving is another matter: `update` refuses to write over a
    /// file it cannot parse (see `ConfigFile`).
    private static func load() -> [String: Any]? {
        switch ConfigFile.read(path) {
        case .missing: return nil
        case .object(let json): return silenceInSeconds(json)
        case .unreadable(let reason):
            FileHandle.standardError.write(Data(
                "warning: \(ConfigFile.Unreadable(path: path, reason: reason)) — using defaults\n".utf8
            ))
            return nil
        }
    }

    /// Up to 0.1.51 the silence stop was kept in minutes. A value the person set then
    /// still counts, and the next save writes it as seconds (MEETONTRACK-282).
    static func silenceInSeconds(_ json: [String: Any]) -> [String: Any] {
        guard var auto = json["auto_record"] as? [String: Any],
              let minutes = auto.removeValue(forKey: "silence_stop_minutes") else { return json }
        if auto["silence_stop_seconds"] == nil, let minutes = minutes as? Double {
            auto["silence_stop_seconds"] = minutes * 60
        }
        var json = json
        json["auto_record"] = auto
        return json
    }

    /// Why the config file can't be used, or nil when it can (or doesn't
    /// exist yet). Doctor shows this; so does every refused save.
    static func loadProblem(at url: URL = path) -> String? {
        guard case .unreadable(let reason) = ConfigFile.read(url) else { return nil }
        return ConfigFile.Unreadable(path: url, reason: reason).description
    }

    /// The whole file for code that inspects more than one setting at once,
    /// such as the AI-choice migration. nil when missing or unreadable.
    static func current() -> [String: Any]? { load() }

    // MARK: - writing

    /// The config file as it is on disk, or an empty object when there isn't
    /// one yet. The settings window reads this to show what has been set,
    /// as distinct from what merely defaults.
    static func raw() -> [String: Any] { load() ?? [:] }

    /// Set (or, with a nil value, clear) one setting, addressed by its path
    /// into the JSON — `["auto_record", "start_delay_seconds"]`.
    ///
    /// Clearing rather than writing the default is deliberate: a config that
    /// only contains what you changed keeps reading as a list of your
    /// decisions, and a default that improves later reaches you instead of
    /// being frozen into your file the first time you opened a window.
    /// Posted after the config file has been written, so that anything on
    /// screen showing a setting can read it again.
    ///
    /// Several surfaces render the same keys — the setup window, both tabs of
    /// the settings window, the status window's live-transcript switch — and
    /// nothing stops two of them being open at once. Without this the one
    /// nobody typed into keeps yesterday's answer until it is reopened, which
    /// looks exactly like the change not having been saved.
    ///
    /// It carries nothing: a listener redraws from the file, which is the
    /// only account of the settings any of them trusts anyway.
    static let didChange = Notification.Name("meetingcopilot.config.didChange")

    @discardableResult
    static func update(path: [String], value: Any?) -> Bool {
        update(file: Config.path, path: path, value: value)
    }

    /// The same against any file, so the protocol is testable without the
    /// person's real config. False when nothing could be saved — the file is
    /// malformed, or the disk refused — with the reason on stderr.
    ///
    /// Bytes that come out the same are not written. That is not an
    /// optimisation: a field commits when it loses focus, and focus is lost
    /// for reasons that are not edits; the file's timestamp is the only claim
    /// anyone has that a setting was changed, and every write wakes every open
    /// window to redraw, so a write from inside a redraw would start a loop.
    @discardableResult
    static func update(file: URL, path: [String], value: Any?) -> Bool {
        guard !path.isEmpty else { return false }
        do {
            let written = try ConfigFile.update(file) { json in
                json = updated(silenceInSeconds(json), path: path, value: value)
            }
            if written { NotificationCenter.default.post(name: didChange, object: nil) }
            return true
        } catch {
            FileHandle.standardError.write(Data(
                "couldn't save \(path.joined(separator: ".")): \(error)\n".utf8))
            return false
        }
    }

    private static func updated(
        _ object: [String: Any], path: [String], value: Any?
    ) -> [String: Any] {
        var object = object
        guard let first = path.first else { return object }
        if path.count == 1 {
            if let value { object[first] = value } else { object.removeValue(forKey: first) }
            return object
        }
        var nested = object[first] as? [String: Any] ?? [:]
        nested = updated(nested, path: Array(path.dropFirst()), value: value)
        if nested.isEmpty { object.removeValue(forKey: first) } else { object[first] = nested }
        return object
    }

    /// Resolve the recordings root from an optional CLI override.
    static func resolveRoot(cliOverride: String?) -> URL {
        if let cliOverride {
            return URL(
                fileURLWithPath: (cliOverride as NSString).expandingTildeInPath,
                isDirectory: true
            )
        }
        return recordingsDir() ?? defaultRoot
    }
}

private extension String {
    /// Keys read from files and the environment arrive with trailing
    /// newlines more often than not.
    var trimmed: String { trimmingCharacters(in: .whitespacesAndNewlines) }
}
