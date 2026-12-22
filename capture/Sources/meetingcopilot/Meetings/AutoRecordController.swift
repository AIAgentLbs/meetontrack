import Foundation

@MainActor
protocol AutoRecordCalendar {
    func justStarted(now: Date, window: TimeInterval) -> [CalendarWatcher.Meeting]
    func bestMatch(for date: Date) -> CalendarWatcher.Meeting?
}

extension CalendarWatcher: AutoRecordCalendar {}

/// Decides on its own when a meeting starts and ends.
///
/// Two independent triggers, either of which is enough: a call app opens the
/// microphone and keeps it open, or a calendar event that looks like a call
/// just started. Stopping is deliberately reluctant — an auto-recording ends
/// only once nobody is holding the mic *and* nothing has come out of the
/// speakers for a while. Recording a few extra silent minutes costs megabytes;
/// stopping early costs the meeting.
///
/// Two backstops exist because the primary rule can be defeated by an app that
/// holds the microphone long after a call ends: silence on both tracks, and a
/// hard duration ceiling. mygranola shipped without the first one and produced
/// three back-to-back recordings totalling about fifteen hours in one night.
///
/// Manual recordings are never touched: if you pressed the button, only you
/// decide when it stops.
@MainActor
final class AutoRecordController {
    /// Asks the owner for state and tells it what to do. Kept as callbacks so
    /// this type holds no session of its own — there is exactly one recorder,
    /// and it lives in AppController.
    var currentSession: (() -> RecordingSession?)?
    var startRecording: ((RecordingSession.Trigger, MeetingContext) -> Void)?
    var stopRecording: ((String) -> Void)?

    /// What the controller is thinking, for the menu. "Why didn't it record?"
    /// is otherwise a question you can only answer with a debugger.
    private(set) var lastDecision = localised("ready", "готов")

    /// Runtime override from the menu bar, independent of the config file.
    /// Turning auto-record off in the menu must be instant and obvious.
    var enabled: Bool {
        didSet {
            if !enabled {
                lastDecision = localised("auto-record off", "автозапись выключена")
            }
            micActiveSince = nil
        }
    }

    private let calendar: (any AutoRecordCalendar)?
    private let loadSettings: () -> Config.AutoRecordSettings
    private let checkMic: (Config.AutoRecordSettings) -> MicActivityMonitor.Result
    private let now: () -> Date
    private let skips: () -> [SkipRecording.Call]?
    private let microphone: @MainActor () -> SetupPermissions.State
    private let notifyMicrophoneMissing: @MainActor () -> Void
    private var timer: Timer?
    private var micActiveSince: Date?
    private var micIdleSince: Date?
    private var handledEventIDs = Set<String>()
    private enum StandDown { case untilRelease, afterQuiet }
    private var standDown: StandDown?
    private var quietFamilies: [String] = []
    /// The start of the stored call skipped while the mic was held. That call
    /// stays skipped, even past its scheduled end, until the call app lets go
    /// of the mic, or until Undo in MeetOnTrack removes it from the file.
    private var skippedCallStart: Date?
    private var lastCalendarCheck = Date.distantPast
    private var currentEventEnd: Date?

    private static let tick: TimeInterval = 5
    /// A calendar query is the expensive part of the loop, and events don't
    /// start more precisely than this anyway.
    private static let calendarInterval: TimeInterval = 25
    /// How late an event may be picked up after its start time.
    private static let calendarWindow: TimeInterval = 3 * 60
    /// How long the far end must have been quiet before a finished calendar
    /// event may end the recording. Named rather than written twice, because
    /// the discard rule below has to subtract exactly this number and a pair
    /// of literals drifts apart the first time one of them is tuned.
    nonisolated static let calendarEndQuiet: TimeInterval = 60

    init(
        settings: Config.AutoRecordSettings,
        calendar: (any AutoRecordCalendar)?,
        loadSettings: @escaping () -> Config.AutoRecordSettings = Config.autoRecord,
        checkMic: @escaping (Config.AutoRecordSettings) -> MicActivityMonitor.Result = {
            MicActivityMonitor.check(callApps: $0.callApps, ignoring: $0.ignoreApps)
        },
        now: @escaping () -> Date = Date.init,
        skips: @escaping () -> [SkipRecording.Call]? = { SkipRecording.calls() },
        microphone: @escaping @MainActor () -> SetupPermissions.State = SetupPermissions.microphone,
        notifyMicrophoneMissing: @escaping @MainActor () -> Void = Notifications.microphoneMissing
    ) {
        self.enabled = settings.enabled
        self.calendar = calendar
        self.loadSettings = loadSettings
        self.checkMic = checkMic
        self.now = now
        self.skips = skips
        self.microphone = microphone
        self.notifyMicrophoneMissing = notifyMicrophoneMissing
    }

    func start() {
        timer?.invalidate()
        let timer = Timer(timeInterval: Self.tick, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
        RunLoop.main.add(timer, forMode: .common)
        self.timer = timer
    }

    func stop() {
        timer?.invalidate()
        timer = nil
    }

    /// The user started a recording by hand — don't treat it as ours.
    func noteManualStart() {
        currentEventEnd = nil
        standDown = nil
    }

    /// The user stopped a recording by hand. Whatever is holding the mic, they
    /// don't want it recorded; stay out of the way until that call actually
    /// ends, and consider the current calendar event dealt with.
    func noteManualStop() {
        standDown = .untilRelease
        micActiveSince = nil
        currentEventEnd = nil
        if let event = calendar?.bestMatch(for: now()) {
            handledEventIDs.insert(event.id)
        }
    }

    // MARK: -

    func tick() {
        let settings = loadSettings()
        guard enabled, settings.enabled else {
            lastDecision = localised("auto-record off", "автозапись выключена")
            return
        }

        let now = now()
        let mic = checkMic(settings)

        if mic.active {
            if micActiveSince == nil { micActiveSince = now }
            micIdleSince = nil
        } else {
            micActiveSince = nil
            if micIdleSince == nil { micIdleSince = now }
        }

        if let session = currentSession?() {
            evaluateStop(session: session, settings: settings, now: now, mic: mic)
        } else {
            evaluateStart(settings: settings, now: now, mic: mic)
        }
    }

    // MARK: - start

    private func evaluateStart(
        settings: Config.AutoRecordSettings,
        now: Date,
        mic: MicActivityMonitor.Result
    ) {
        if standDown != nil {
            let idleFor = micIdleSince.map { now.timeIntervalSince($0) } ?? 0
            if !mic.active && idleFor > settings.stopDelay {
                standDown = nil
            } else {
                lastDecision = localised(
                    "paused until the call app lets go of the mic",
                    "пауза, пока приложение звонка не освободит микрофон")
                guard standDown == .afterQuiet else { return }
                // MEETONTRACK-283: time output only after seeing it off after the stop.
                if mic.active && !mic.hasOutput { quietFamilies = mic.families }
                if !mic.hasOutput || quietFamilies.isEmpty || quietFamilies != mic.families {
                    micActiveSince = nil
                }
            }
        }

        // The person chose in MeetOnTrack not to record this call. Manual
        // starts never come through here, so they still work.
        // nil: the file could not be read, which is not an Undo.
        let calls = skips()
        if let latched = skippedCallStart,
           calls.map({ !$0.contains(where: { $0.start == latched }) }) == true
            || !mic.active && (micIdleSince.map { now.timeIntervalSince($0) } ?? 0) > settings.stopDelay {
            skippedCallStart = nil
        }
        if let start = skippedCallStart ?? calls?.first(where: { $0.covers(now) })?.start {
            if mic.active { skippedCallStart = start }
            lastDecision = localised("skipped: chosen in MeetOnTrack", "пропуск: выбрано в MeetOnTrack")
            return
        }

        if settings.calendar, let calendar,
           now.timeIntervalSince(lastCalendarCheck) >= Self.calendarInterval {
            lastCalendarCheck = now
            let started = calendar.justStarted(now: now, window: Self.calendarWindow)
            if let event = started.first(where: { !handledEventIDs.contains($0.id) }) {
                handledEventIDs.insert(event.id)
                currentEventEnd = event.end
                lastDecision =
                    localised("started from calendar: ", "начала по календарю: ") + event.title
                // The call app usually grabs the mic a moment after the event
                // starts, so it may be nil here — the calendar carries the name.
                begin(.calendar, MeetingContext(
                    meeting: event, app: mic.names.first, appFamilies: mic.families))
                return
            }
        }

        if standDown == .afterQuiet && micActiveSince == nil { return }
        guard settings.micActivity else {
            lastDecision = localised("ready, watching the calendar", "готов, слежу за календарём")
            return
        }
        guard let since = micActiveSince else {
            lastDecision = mic.allHolders.isEmpty
                ? localised("ready", "готов")
                : localised("mic held by ", "микрофон занят: ")
                    + mic.allHolders.joined(separator: ", ")
                    + localised(" — not a call app", " — это не приложение для звонков")
            return
        }

        let held = now.timeIntervalSince(since)
        guard held >= settings.startDelay else {
            lastDecision = localised(
                "\(mic.names.joined(separator: ", ")) on the mic for \(Int(held))s",
                "\(mic.names.joined(separator: ", ")) держит микрофон \(Int(held)) с")
            return
        }
        let event = calendar?.bestMatch(for: now)
        if let event { handledEventIDs.insert(event.id) }
        currentEventEnd = event?.end
        lastDecision = localised(
            "started from mic activity (\(mic.names.first ?? "call app"))",
            "начала по микрофону (\(mic.names.first ?? "приложение звонка"))")
        begin(.micActivity, MeetingContext(
            meeting: event, app: mic.names.first, appFamilies: mic.families))
    }

    /// An automatic start. Without microphone access only the far end is
    /// recorded, which is still worth keeping, so it starts anyway and the
    /// person is told; "not asked yet" is left to the system prompt.
    private func begin(_ trigger: RecordingSession.Trigger, _ context: MeetingContext) {
        standDown = nil
        if microphone() == .denied { notifyMicrophoneMissing() }
        startRecording?(trigger, context)
    }

    // MARK: - stop

    private func evaluateStop(
        session: RecordingSession,
        settings: Config.AutoRecordSettings,
        now: Date,
        mic: MicActivityMonitor.Result
    ) {
        let elapsed = now.timeIntervalSince(session.startedAt)

        // The ceiling applies to manual recordings too: whatever this is, it
        // stopped being a meeting hours ago.
        if elapsed > settings.maxDuration {
            lastDecision = localised(
                "stopped at the duration ceiling", "остановила на пределе длительности")
            standDown = .untilRelease
            micActiveSince = nil
            stopRecording?("max-duration")
            return
        }
        guard session.trigger != .manual else {
            lastDecision = localised("manual recording in progress", "идёт ручная запись")
            return
        }

        let micQuietFor = now.timeIntervalSince(session.lastMicSoundAt ?? session.startedAt)
        let farEndQuietFor = now.timeIntervalSince(session.lastSystemSoundAt ?? session.startedAt)

        if let reason = Self.backstopStop(
            trigger: session.trigger, levelsMeasurable: session.levelsMeasurable,
            callTrackStalled: session.callTrackStalled,
            callAppHasOutput: session.callAppHasOutput, paused: session.isPaused,
            farEndNeverHeard: session.farEndProblem(now: now) != nil,
            micSpeechQuietFor: session.lastMicSpeechAt.map { now.timeIntervalSince($0) },
            callAppHoldsMic: mic.active,
            micQuietFor: micQuietFor, farEndQuietFor: farEndQuietFor, settings: settings) {
            let minutes = Int(settings.silenceStop / 60)
            lastDecision = reason == "silence"
                ? localised("stopped after \(minutes) min of silence",
                            "остановила после \(minutes) мин тишины")
                : localised("stopped after \(minutes) min with no call audio",
                            "остановила после \(minutes) мин без звука звонка")
            standDown = .afterQuiet
            quietFamilies = []
            micActiveSince = nil
            stopRecording?(reason)
            return
        }

        // The scheduled meeting is over, the mic is free, and the far end has
        // gone quiet: three agreeing signals, stop without waiting out the
        // full idle delay.
        if let end = currentEventEnd, now > end.addingTimeInterval(120),
           !mic.active, farEndQuietFor > Self.calendarEndQuiet {
            lastDecision = localised(
                "stopped — calendar event ended", "остановила — событие календаря кончилось")
            stopRecording?("calendar-event-ended")
            return
        }

        let micIdleFor = micIdleSince.map { now.timeIntervalSince($0) } ?? 0
        if !mic.active, micIdleFor > settings.stopDelay, farEndQuietFor > settings.stopDelay {
            lastDecision = localised("stopped — the call ended", "остановила — звонок кончился")
            stopRecording?("call-ended")
            return
        }

        lastDecision = mic.active
            ? localised("meeting in progress", "идёт встреча")
            : localised(
                "quiet for \(Int(min(micIdleFor, farEndQuietFor)))s",
                "тихо уже \(Int(min(micIdleFor, farEndQuietFor))) с")
    }

    /// The two backstops that end an automatic recording whoever holds the
    /// microphone: silence on both tracks, and no call audio on the far-end
    /// track. Both wait `silenceStop`, measured per track.
    ///
    /// The second exists because room noise keeps the mic track "speaking":
    /// on 2026.11.08 a browser kept the mic after a call and an empty room
    /// was recorded for 4.8 hours (MEETONTRACK-137). Reusing `silenceStop` keeps a call whose
    /// far end is merely quiet for a few minutes (a long monologue of yours)
    /// recording, and needs no new setting.
    nonisolated static func backstopStop(
        trigger: RecordingSession.Trigger,
        levelsMeasurable: Bool,
        callTrackStalled: Bool = false,
        callAppHasOutput: Bool = false,
        paused: Bool = false,
        farEndNeverHeard: Bool = false,
        micSpeechQuietFor: TimeInterval? = nil,
        callAppHoldsMic: Bool = false,
        micQuietFor: TimeInterval,
        farEndQuietFor: TimeInterval,
        settings: Config.AutoRecordSettings
    ) -> String? {
        // "Can't measure" and "silent" look identical; only one may end a meeting.
        guard trigger != .manual, levelsMeasurable else { return nil }
        guard farEndQuietFor > settings.silenceStop else { return nil }
        if micQuietFor > settings.silenceStop { return "silence" }
        // A stalled call-track file is our outage, not the call ending.
        // A paused recording is the user's choice; stopping it would make it unresumable.
        if callTrackStalled || paused { return nil }
        // A far end never heard all session while you keep talking is our
        // capture failing, not the call ending: on 2026.11.23 a dead tap ended
        // a live call at 20 minutes (MEETONTRACK-189 P0-1). Silence on both
        // tracks and the duration ceiling still apply.
        if farEndNeverHeard { return nil }
        // The far end silent while the call app still holds the mic and plays,
        // and live recognition still hears you speak: the tap lost the call
        // mid-meeting. On 2026.11.26 this ended a talk 10 min early,
        // mid-sentence (MEETONTRACK-207). Words, not mic level, so room noise
        // after a call (MEETONTRACK-137) does not hold the recording; bounded,
        // so talk near a browser that never let go still ends it.
        // ponytail: without live recognition there is no word evidence and the
        // old two-window bound applies; a dead tap and an idle browser stream
        // look identical at the capture level.
        if callAppHasOutput, callAppHoldsMic, let speech = micSpeechQuietFor,
           speech <= settings.silenceStop, farEndQuietFor <= 6 * settings.silenceStop { return nil }
        // Open output I/O is not audible samples: a browser keeps a silent
        // stream open after a call. It buys one more window, long after tap
        // recovery (3 attempts, 20 s apart) has had its chance, then the rule
        // fires anyway (MEETONTRACK-138).
        if callAppHasOutput, farEndQuietFor <= 2 * settings.silenceStop { return nil }
        return "no-call-audio"
    }

    // MARK: - discard

    /// The quiet an automatic recording had to sit through before this reason
    /// could fire. None of it was the meeting: `call-ended` means nobody
    /// touched the microphone for `stopDelay`, `silence` means neither track
    /// made a sound for `silenceStop`, and `calendar-event-ended` means the
    /// far end was quiet for `calendarEndQuiet` after the event was over.
    ///
    /// `nil` for every other reason, because the others say nothing about
    /// whether a meeting happened: "app-quit" and "max-duration" mean we
    /// stopped it, not that it ended. Treating those as evidence threw away
    /// the first fifteen seconds of a genuine call that happened to start
    /// while meetingcopilot was being reinstalled (2026.08.18).
    nonisolated static func trailingQuiet(
        for reason: String, settings: Config.AutoRecordSettings
    ) -> TimeInterval? {
        switch reason {
        case "call-ended": return settings.stopDelay
        case "silence": return settings.silenceStop
        case "calendar-event-ended": return calendarEndQuiet
        default: return nil
        }
    }

    /// Whether a finished recording was too short to have been a meeting.
    ///
    /// The length compared against `minDuration` is the meeting's, not the
    /// file's: the recording keeps running for as long as the stop rule waits,
    /// and the wait is a property of the rule rather than of the call. Left in
    /// terms of the file, the comparison could never be true — the shortest
    /// automatic recording that can exist is longer than the shortest wait
    /// that can end one — so the discard shipped unreachable and every
    /// nineteen-second join was kept (`.issues/008`).
    ///
    /// Measuring from the recording's start still under-counts the meeting by
    /// the `startDelay` of pre-roll that had already passed before we started,
    /// which errs a little towards throwing away — the direction the setting
    /// exists for.
    ///
    /// A parameter rather than a `Config.autoRecord()` call inside, and a free
    /// function rather than four lines inside the closure that stops a
    /// session, because a rule nothing can call is a rule nothing can check.
    nonisolated static func shouldDiscard(
        trigger: RecordingSession.Trigger,
        reason: String,
        duration: TimeInterval,
        settings: Config.AutoRecordSettings
    ) -> Bool {
        // If you pressed the button, only you decide what it was worth.
        guard trigger != .manual else { return false }
        guard let quiet = trailingQuiet(for: reason, settings: settings) else { return false }
        return duration - quiet < settings.minDuration
    }
}
