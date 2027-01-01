import Foundation

@MainActor
protocol AutoRecordCalendar {
    func justStarted(now: Date, window: TimeInterval) -> [CalendarWatcher.Meeting]
    func bestMatch(for date: Date) -> CalendarWatcher.Meeting?
}

extension CalendarWatcher: AutoRecordCalendar {}

/// MEETONTRACK-203. Keep the original deadline and reason while its evidence
/// holds, even if another rule becomes eligible during the countdown.
struct AutoStopCountdown {
    static let duration: TimeInterval = 120
    fileprivate(set) var pending: (reason: String, deadline: Date)?
    private(set) var durationRestartedAt: Date?
    private var active = Set<String>()
    private var kept = Set<String>()
    private var micReleased = false

    mutating func update(
        reasons: [String], now: Date, micActive: Bool? = false
    ) -> (reason: String, elapsed: TimeInterval, nextCall: Bool)? {
        active = Set(reasons)
        kept.formIntersection(active)
        if let pending {
            if micActive == false { micReleased = true }
            let nextCall = micActive == true && (pending.reason == "call-ended" || pending.reason == "calendar-event-ended"
                || (pending.reason == "call-window-closed" && micReleased))
            let stillActive = active.contains(pending.reason)
            if nextCall || (stillActive && now >= pending.deadline) {
                let elapsed = Self.duration + now.timeIntervalSince(pending.deadline)
                reset()
                return (pending.reason, max(0, elapsed), nextCall)
            }
            if stillActive { return nil }
        }
        micReleased = micActive == false
        pending = reasons.first(where: { !kept.contains($0) }).map {
            ($0, now.addingTimeInterval(Self.duration))
        }
        return nil
    }

    mutating func keepRecording(now: Date) {
        guard pending != nil else { return }
        // A second rule already true for the same quiet stretch isn't fresh evidence.
        kept = active
        if kept.remove("max-duration") != nil { durationRestartedAt = now }
        pending = nil
    }

    mutating func reset() { self = Self() }
}

/// Decides on its own when a meeting starts and ends.
///
/// Two independent triggers, either of which is enough: a call app opens the
/// microphone and keeps it open, or a calendar event that looks like a call
/// just started. Unless the Mac sleeps or the call app quits, wait for both
/// mic release and quiet speakers. Stopping early costs the meeting.
///
/// Two backstops exist because the primary rule can be defeated by an app that
/// holds the microphone long after a call ends: silence on both tracks, and a
/// hard duration ceiling. mygranola shipped without the first one and produced
/// three back-to-back recordings totalling about fifteen hours in one night.
///
/// Only the duration ceiling applies to a manual recording.
@MainActor
final class AutoRecordController {
    /// Asks the owner for state and tells it what to do. Kept as callbacks so
    /// this type holds no session of its own — there is exactly one recorder,
    /// and it lives in AppController.
    var currentSession: (() -> RecordingSession?)?
    var startRecording: ((RecordingSession.Trigger, MeetingContext) -> Void)?
    var stopRecording: ((String, TimeInterval) -> Void)?
    var onCountdownChange: ((Date?) -> Void)?
    private(set) var countdown = AutoStopCountdown() {
        didSet {
            if oldValue.pending?.deadline != countdown.pending?.deadline {
                onCountdownChange?(countdown.pending?.deadline)
            }
        }
    }

    /// What the controller is thinking, for the menu. "Why didn't it record?"
    /// is otherwise a question you can only answer with a debugger.
    private(set) var lastDecision = localised("ready", "готов")

    /// Runtime override from the menu bar, independent of the config file.
    /// Turning auto-record off in the menu must be instant and obvious.
    var enabled: Bool {
        didSet {
            if !enabled {
                countdown.reset()
                lastDecision = localised("auto-record off", "автозапись выключена")
            }
            micActiveSince = nil
            unavailableMicTicks = 0
        }
    }

    private let calendar: (any AutoRecordCalendar)?
    private let loadSettings: () -> Config.AutoRecordSettings
    private let checkMic: ((Config.AutoRecordSettings) -> MicActivityMonitor.Result)?
    private let now: () -> Date
    private let skips: () -> [SkipRecording.Call]?
    private let notifyMicrophoneMissing: @MainActor () -> Void
    private var timer: Timer?
    private var sampling: Task<Void, Never>?
    private var pendingQuit: (session: RecordingSession, bundleID: String)?
    private var sleeping = false
    private var sleepTicks = 0
    private var wakeWaiters: [CheckedContinuation<Void, Never>] = []
    private var micActiveSince: Date?
    private var micIdleSince: Date?
    private var unavailableMicTicks = 0
    private var handledEventIDs = Set<String>()
    private var startingEventID: String?
    private var failureShown = false
    private enum StandDown { case untilRelease, afterQuiet }
    private var standDown: StandDown?
    private var quietFamilies: [String] = []
    /// The start of the stored call skipped while the mic was held. That call
    /// stays skipped, even past its scheduled end, until the call app lets go
    /// of the mic, or until Undo in MeetOnTrack removes it from the file.
    private var skippedCallStart: Date?
    private var lastCalendarCheck = Date.distantPast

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
        checkMic: ((Config.AutoRecordSettings) -> MicActivityMonitor.Result)? = nil,
        now: @escaping () -> Date = Date.init,
        skips: @escaping () -> [SkipRecording.Call]? = { SkipRecording.calls() },
        notifyMicrophoneMissing: @escaping @MainActor () -> Void = Notifications.microphoneMissing
    ) {
        self.enabled = settings.enabled
        self.calendar = calendar
        self.loadSettings = loadSettings
        self.checkMic = checkMic
        self.now = now
        self.skips = skips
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
        sampling?.cancel()
        pendingQuit = nil
        countdown.reset()
    }

    // MEETONTRACK-228. Close the files inside willSleep. A pre-sleep sample
    // must never start another session, even if it returns after didWake.
    func willSleep() {
        sleeping = true
        sleepTicks = 0
        sampling?.cancel()
        pendingQuit = nil
        if let session = currentSession?() {
            stopImmediately(session, on: .sleep)
        } else {
            resetMicTiming()
        }
    }

    func didWake() {
        sleeping = false
        for waiter in wakeWaiters { waiter.resume() }
        wakeWaiters.removeAll()
    }

    func waitUntilAwake() async {
        if sleeping { await withCheckedContinuation { wakeWaiters.append($0) } }
    }

    func applicationTerminated(_ bundleID: String) {
        guard !sleeping, let session = currentSession?(), session.trigger != .manual,
              !session.isPaused, session.micAppIDs.contains(bundleID) else { return }
        pendingQuit = (session, bundleID)
        // A handoff can happen between ticks. Ask again, off the main thread.
        sampleMic(loadSettings())
    }

    func keepRecording() { countdown.keepRecording(now: now()) }

    // Web Stop pauses first for Undo. An older deadline must not beat its manual stop.
    func notePause() {
        sampling?.cancel()
        pendingQuit = nil
        countdown.pending = nil
    }

    /// The user started a recording by hand — don't treat it as ours.
    func noteManualStart() {
        countdown.reset()
        standDown = nil
    }

    /// The user stopped a recording by hand. Whatever is holding the mic, they
    /// don't want it recorded; stay out of the way until that call actually
    /// ends, and consider the current calendar event dealt with.
    func noteManualStop() {
        sampling?.cancel()
        pendingQuit = nil
        standDown = .untilRelease
        micActiveSince = nil
        countdown.reset()
        if let event = calendar?.bestMatch(for: now()) {
            handledEventIDs.insert(event.id)
        }
    }

    // MARK: -

    func tick() {
        if sleeping {
            // Count running ticks, since wall time also includes time asleep.
            sleepTicks += 1
            guard TimeInterval(sleepTicks) * Self.tick >= 120 else { return }
            didWake()
        }
        let settings = loadSettings()
        guard enabled, settings.enabled else {
            countdown.reset()
            unavailableMicTicks = 0
            lastDecision = localised("auto-record off", "автозапись выключена")
            return
        }

        sampleMic(settings)
    }

    private func sampleMic(_ settings: Config.AutoRecordSettings) {
        sampling?.cancel()
        if let checkMic {
            evaluate(settings, mic: checkMic(settings))
        } else {
            sampling = Task {
                guard !Task.isCancelled else { return }
                let mic = await MicActivityMonitor.sample(settings)
                guard !Task.isCancelled, pendingQuit != nil || (enabled && timer != nil) else { return }
                evaluate(settings, mic: mic)
            }
        }
    }

    private func evaluate(_ settings: Config.AutoRecordSettings, mic: MicActivityMonitor.Result) {
        let now = now()
        unavailableMicTicks = mic.available ? 0 : unavailableMicTicks + 1
        if !mic.available {
            // A missed sample cannot prove a release or interrupt a known hold.
            micIdleSince = nil
        } else if mic.active {
            if micActiveSince == nil { micActiveSince = now }
            micIdleSince = nil
        } else {
            micActiveSince = nil
            if micIdleSince == nil { micIdleSince = now }
            if startingEventID == nil { failureShown = false }
        }

        // A handoff resets the idle clock above. Retry a missed quit sample on the next tick.
        if let quit = pendingQuit, mic.available {
            pendingQuit = nil
            guard currentSession?() === quit.session else { return }
            stopImmediately(quit.session, on: .appQuit(quit.bundleID, mic))
            return
        }
        if let session = currentSession?() {
            if session.trigger == .calendar, session.micAppIDs.isEmpty, mic.available, mic.active {
                session.micAppIDs = mic.callAppIDs
            }
            evaluateStop(session: session, settings: settings, now: now, mic: mic)
        } else {
            countdown.reset()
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
            } else if mic.available {
                lastDecision = localised(
                    "paused until the call app lets go of the mic",
                    "пауза, пока приложение звонка не освободит микрофон")
                guard standDown == .afterQuiet else { return }
                // MEETONTRACK-283: time output only after seeing it off after the stop.
                if mic.active && !mic.hasOutput { quietFamilies = mic.families }
                if !mic.hasOutput || quietFamilies.isEmpty || quietFamilies != mic.families {
                    micActiveSince = nil
                }
            } else if standDown == .untilRelease {
                return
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
                lastDecision =
                    localised("started from calendar: ", "начала по календарю: ") + event.title
                // The call app usually grabs the mic a moment after the event
                // starts, so it may be nil here — the calendar carries the name.
                begin(.calendar, event: event, mic: mic)
                return
            }
        }

        if standDown == .afterQuiet && micActiveSince == nil { return }
        guard settings.micActivity else {
            lastDecision = localised("ready, watching the calendar", "готов, слежу за календарём")
            return
        }
        guard mic.available else {
            guard unavailableMicTicks >= 3 else { return }
            lastDecision = localised("Can’t check microphone activity. Start recording manually.",
                                     "Не удаётся проверить активность микрофона. Начните запись вручную.")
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
        lastDecision = localised(
            "started from mic activity (\(mic.names.first ?? "call app"))",
            "начала по микрофону (\(mic.names.first ?? "приложение звонка"))")
        begin(.micActivity, event: calendar?.bestMatch(for: now), mic: mic)
    }

    private func begin(_ trigger: RecordingSession.Trigger, event: CalendarWatcher.Meeting?,
                       mic: MicActivityMonitor.Result) {
        standDown = nil
        if startingEventID != event?.id { failureShown = false }
        startingEventID = nil
        if let event, handledEventIDs.insert(event.id).inserted { startingEventID = event.id }
        startRecording?(trigger, MeetingContext(meeting: event, mic: mic))
    }

    /// The prompt itself can be refused, so report its outcome, not the preflight.
    func noteMicrophoneStart(_ result: RecordingSession.MicStart) {
        failureShown = false
        if result == .denied { notifyMicrophoneMissing() }
    }

    /// Only a real recording consumes an event. A failed start isn't a manual Stop.
    @discardableResult
    func noteStartFailure() -> Bool {
        if let startingEventID { handledEventIDs.remove(startingEventID) }
        micActiveSince = nil
        lastDecision = localised("Recording did not start", "Запись не началась")
        defer { failureShown = true }
        return !failureShown
    }

    // MARK: - stop

    private func resetMicTiming() {
        micActiveSince = nil
        micIdleSince = nil
        unavailableMicTicks = 0
    }

    enum EndSignal {
        case sleep
        case appQuit(String, MicActivityMonitor.Result)
    }

    nonisolated static func immediateStop(
        trigger: RecordingSession.Trigger, micAppIDs: Set<String>, signal: EndSignal
    ) -> String? {
        guard trigger != .manual else { return nil }
        switch signal {
        case .sleep: return "system-sleep"
        case .appQuit(let id, let mic):
            // Core Audio can still list the exiting app's helper. Any other holder wins.
            guard micAppIDs.contains(id), mic.available,
                  mic.appBundleIDs.isEmpty || mic.appBundleIDs == [id] else { return nil }
            return "call-app-quit"
        }
    }

    private func stopImmediately(_ session: RecordingSession, on signal: EndSignal) {
        guard let reason = Self.immediateStop(
            trigger: session.trigger, micAppIDs: session.micAppIDs, signal: signal) else { return }
        resetMicTiming()
        countdown.reset()
        lastDecision = localised("stopped — the call ended", "остановила — звонок кончился")
        stopRecording?(reason, 0)
    }

    private func evaluateStop(
        session: RecordingSession,
        settings: Config.AutoRecordSettings,
        now: Date,
        mic: MicActivityMonitor.Result
    ) {
        var reasons: [String] = []
        let durationStart = countdown.durationRestartedAt ?? session.startedAt
        if now.timeIntervalSince(durationStart) >= settings.maxDuration {
            reasons.append("max-duration")
        }
        if session.trigger == .manual {
            lastDecision = localised("manual recording in progress", "идёт ручная запись")
        } else {
            let micIdleFor = micIdleSince.map { now.timeIntervalSince($0) } ?? 0
            let farEndQuietFor = now.timeIntervalSince(session.lastSystemSoundAt ?? session.startedAt)
            let start = session.context.scheduledStart
            let end = session.context.scheduledEnd
            if !session.isPaused, session.callWindow.end.ended(
                at: now, lastSystemSoundAt: session.lastSystemSoundAt, lastMicSpeechAt: session.lastMicSpeechAt) {
                reasons.append("call-window-closed")
            }
            if let reason = Self.backstopStop(
                trigger: session.trigger, levelsMeasurable: session.levelsMeasurable,
                callTrackStalled: session.callTrackStalled,
                pendingRecoveryAttempts: session.pendingRecoveryAttempts,
                eventInProgress: (start ?? .distantFuture) <= now && now < (end ?? .distantPast),
                callAppHasOutput: session.callAppHasOutput, paused: session.isPaused,
                farEndNeverHeard: session.farEndProblem(now: now) != nil,
                micSpeechQuietFor: session.lastMicSpeechAt.map { now.timeIntervalSince($0) },
                callAppHoldsMic: mic.active,
                micQuietFor: now.timeIntervalSince(session.lastMicSoundAt ?? session.startedAt),
                farEndQuietFor: farEndQuietFor, settings: settings) {
                reasons.append(reason)
            }
            if let end, now > end.addingTimeInterval(120),
               mic.available, !mic.active, farEndQuietFor > Self.calendarEndQuiet {
                reasons.append("calendar-event-ended")
            }
            if mic.available, !mic.active, micIdleFor > settings.stopDelay, farEndQuietFor > settings.stopDelay {
                reasons.append("call-ended")
            }
            if mic.available {
                lastDecision = mic.active
                    ? localised("meeting in progress", "идёт встреча")
                    : localised(
                        "quiet for \(Int(min(micIdleFor, farEndQuietFor)))s",
                        "тихо уже \(Int(min(micIdleFor, farEndQuietFor))) с")
            }
        }

        guard let stop = countdown.update(
            reasons: reasons, now: now, micActive: mic.available ? mic.active : nil) else { return }
        let reason = stop.reason
        switch reason {
        case "max-duration":
            lastDecision = localised(
                "stopped at the duration ceiling", "остановила на пределе длительности")
            standDown = .untilRelease
            micActiveSince = nil
        case "silence", "no-call-audio":
            let minutes = Int(settings.silenceStop / 60)
            lastDecision = reason == "silence"
                ? localised("stopped after \(minutes) min of silence",
                            "остановила после \(minutes) мин тишины")
                : localised("stopped after \(minutes) min with no call audio",
                            "остановила после \(minutes) мин без звука звонка")
            standDown = .afterQuiet
            quietFamilies = []
            micActiveSince = nil
        case "call-window-closed":
            // Some apps keep the microphone open after closing their call window.
            if !stop.nextCall && (mic.active || !mic.available) {
                standDown = .untilRelease
                micActiveSince = nil
            }
            lastDecision = localised("stopped — the call ended", "остановила — звонок кончился")
        case "calendar-event-ended":
            lastDecision = localised(
                "stopped — calendar event ended", "остановила — событие календаря кончилось")
        default:
            lastDecision = localised("stopped — the call ended", "остановила — звонок кончился")
        }
        stopRecording?(reason, stop.elapsed)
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
        pendingRecoveryAttempts: Int? = nil,
        eventInProgress: Bool = false,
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
        // The mic crossed the speech threshold in this window. A bound call
        // protects that speech even with live transcription off (MEETONTRACK-203).
        if eventInProgress { return nil }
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
        if callAppHasOutput, callAppHoldsMic, let speech = micSpeechQuietFor,
           speech <= settings.silenceStop, farEndQuietFor <= 6 * settings.silenceStop { return nil }
        // Open output I/O is not audible samples: a browser keeps a silent
        // stream open after a call. It buys one more window, long after tap
        // recovery (3 attempts, 20 s apart) has had its chance, then the rule
        // fires anyway (MEETONTRACK-138).
        let recovering = pendingRecoveryAttempts.map { $0 < CaptureRecoveryPolicy.silenceAttemptLimit } ?? false
        if callAppHasOutput || recovering, farEndQuietFor <= 2 * settings.silenceStop { return nil }
        return "no-call-audio"
    }

    // MARK: - discard

    /// The quiet an automatic recording had to sit through before this reason
    /// could fire. A call app quitting ends the meeting with no wait. `call-ended` means nobody
    /// touched the microphone for `stopDelay`, `silence` means neither track
    /// made a sound for `silenceStop`, and `calendar-event-ended` means the
    /// far end was quiet for `calendarEndQuiet` after the event was over.
    /// A new call can cut the countdown short. Only subtract the time we actually waited.
    ///
    /// `nil` for every other reason, because the others say nothing about
    /// whether a meeting happened: "system-sleep", "app-quit" and "max-duration" mean we
    /// stopped it, not that it ended. Treating those as evidence threw away
    /// the first fifteen seconds of a genuine call that happened to start
    /// while meetingcopilot was being reinstalled (2026.08.18).
    nonisolated static func trailingQuiet(
        for reason: String, settings: Config.AutoRecordSettings, countdownElapsed: TimeInterval = 0
    ) -> TimeInterval? {
        switch reason {
        case "call-app-quit": return 0
        case "call-ended": return settings.stopDelay + countdownElapsed
        case "call-window-closed": return CallWindowEnd.absence + countdownElapsed
        case "silence": return settings.silenceStop + countdownElapsed
        case "calendar-event-ended": return calendarEndQuiet + countdownElapsed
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
        settings: Config.AutoRecordSettings,
        countdownElapsed: TimeInterval = 0
    ) -> Bool {
        // If you pressed the button, only you decide what it was worth.
        guard trigger != .manual else { return false }
        guard let quiet = trailingQuiet(
            for: reason, settings: settings, countdownElapsed: countdownElapsed) else { return false }
        return duration - quiet < settings.minDuration
    }
}
