import AppKit
import Foundation
import Testing

@testable import meetingcopilot

struct AutoStopCountdownTests {
    private let start = Date(timeIntervalSince1970: 1_000)

    @Test(arguments: ["max-duration", "silence", "no-call-audio", "calendar-event-ended", "call-ended"])
    func expiresWithOriginalReason(_ reason: String) {
        var countdown = AutoStopCountdown()
        #expect(countdown.update(reasons: [reason], now: start) == nil)
        #expect(countdown.pending?.deadline == start.addingTimeInterval(120))
        let overlap = ["max-duration", reason]
        #expect(countdown.update(reasons: overlap, now: start.addingTimeInterval(119)) == nil)
        let stop = countdown.update(reasons: overlap, now: start.addingTimeInterval(120))
        #expect(stop?.reason == reason)
        #expect(stop?.elapsed == 120)
        #expect(countdown.pending == nil)
    }

    @Test("Keep dismisses existing evidence until it clears, without disabling a new rule")
    func keepAndRearm() {
        var countdown = AutoStopCountdown()
        let quiet = ["calendar-event-ended", "call-ended"]
        #expect(countdown.update(reasons: quiet, now: start) == nil)
        countdown.keepRecording(now: start)
        #expect(countdown.pending == nil)
        #expect(countdown.update(reasons: quiet, now: start.addingTimeInterval(180)) == nil)
        #expect(countdown.pending == nil)
        #expect(countdown.update(reasons: quiet + ["max-duration"], now: start.addingTimeInterval(181)) == nil)
        #expect(countdown.pending?.reason == "max-duration")
        #expect(countdown.update(reasons: [], now: start.addingTimeInterval(182)) == nil)
        #expect(countdown.update(reasons: quiet, now: start.addingTimeInterval(183)) == nil)
        #expect(countdown.pending?.reason == "calendar-event-ended")
        #expect(countdown.pending?.deadline == start.addingTimeInterval(303))
    }

    @Test(arguments: ["silence", "no-call-audio"])
    func evidenceGone(_ backstop: String) {
        var countdown = AutoStopCountdown()
        #expect(countdown.update(reasons: [backstop], now: start, micActive: true) == nil)
        #expect(countdown.update(reasons: [], now: start.addingTimeInterval(30), micActive: true) == nil)
        #expect(countdown.pending == nil)
        #expect(countdown.update(reasons: [backstop], now: start.addingTimeInterval(31)) == nil)
        #expect(countdown.update(reasons: ["call-ended"], now: start.addingTimeInterval(120)) == nil)
        #expect(countdown.pending?.deadline == start.addingTimeInterval(240))
        // Far-end sound without a new mic grab cancels even at expiry.
        #expect(countdown.update(reasons: [], now: start.addingTimeInterval(240)) == nil)
        #expect(countdown.pending == nil)
    }

    @Test("User Stop clears the deadline and any kept rule for the next recording")
    func userStop() {
        var countdown = AutoStopCountdown()
        #expect(countdown.update(reasons: ["silence"], now: start) == nil)
        countdown.keepRecording(now: start)
        #expect(countdown.update(reasons: ["silence", "max-duration"], now: start.addingTimeInterval(1)) == nil)
        #expect(countdown.pending?.reason == "max-duration")
        countdown.reset()
        #expect(countdown.pending == nil)
        #expect(countdown.update(reasons: ["silence"], now: start.addingTimeInterval(121)) == nil)
        #expect(countdown.pending?.reason == "silence")
    }

    @Test(arguments: ["call-ended", "calendar-event-ended", "max-duration", "manual", "web-stop", "keep", "keep-max"])
    @MainActor
    func controllerCountdown(_ scenario: String) throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        var settings = Config.AutoRecordSettings()
        let ceiling = scenario == "max-duration" || scenario == "keep-max"
        settings.maxDuration = ceiling ? 60 : 3600
        var clock = Date()
        let context = scenario == "calendar-event-ended"
            ? MeetingContext(scheduledStart: clock.addingTimeInterval(-3600), scheduledEnd: clock)
            : .empty
        var session: RecordingSession? = try RecordingSession(
            root: root, context: context, trigger: ceiling ? .manual : .micActivity)
        var active = false
        var prompt: Date?
        var stops: [String] = []
        let controller = AutoRecordController(
            settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in .init(active: active, names: [], families: [], allHolders: []) },
            now: { clock }, skips: { [] })
        controller.currentSession = { session }
        controller.stopRecording = { reason, _ in stops.append(reason); session = nil }
        controller.onCountdownChange = { prompt = $0 }

        controller.tick()
        clock.addTimeInterval(125)
        controller.tick()
        #expect(stops.isEmpty)
        #expect(prompt == clock.addingTimeInterval(120))
        clock.addTimeInterval(119)
        switch scenario {
        case "manual":
            controller.noteManualStop()
            session = nil
        case "web-stop":
            controller.notePause()
            clock.addTimeInterval(1)
            controller.tick()
            #expect(stops.isEmpty)
            controller.noteManualStop()
            session = nil
        case "keep":
            controller.keepRecording()
            active = true
        case "keep-max":
            controller.keepRecording()
            clock.addTimeInterval(settings.maxDuration - 1)
            controller.tick()
            #expect(prompt == nil)
            clock.addTimeInterval(1)
            controller.tick()
            #expect(prompt == clock.addingTimeInterval(120))
            clock.addTimeInterval(120)
            controller.tick()
            #expect(stops == ["max-duration"])
            return
        default: break
        }
        clock.addTimeInterval(1)
        controller.tick()
        #expect(prompt == nil)
        let automatic = ["call-ended", "calendar-event-ended", "max-duration"].contains(scenario)
        #expect(stops == (automatic ? [scenario] : []))
    }

    @Test func windowCountdownNeedsAConfirmedMicRelease() {
        var countdown = AutoStopCountdown()
        let reasons = ["call-window-closed"]
        #expect(countdown.update(reasons: reasons, now: start, micActive: true) == nil)
        #expect(countdown.update(reasons: reasons, now: start.addingTimeInterval(5), micActive: nil) == nil)
        #expect(countdown.update(reasons: reasons, now: start.addingTimeInterval(10), micActive: true) == nil)
        #expect(countdown.update(reasons: reasons, now: start.addingTimeInterval(15), micActive: false) == nil)
        let stop = countdown.update(reasons: [], now: start.addingTimeInterval(20), micActive: true)
        #expect(stop?.reason == "call-window-closed")
        #expect(stop?.elapsed == 20)
    }

    @Test(arguments: ["call-ended", "calendar-event-ended", "call-window-closed"])
    @MainActor
    func nextCallCutsCountdownShort(_ reason: String) throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        var settings = Config.AutoRecordSettings()
        settings.silenceStop = 3600
        let calendar = reason == "calendar-event-ended"
        let context = calendar ? MeetingContext(scheduledEnd: Date()) : .empty
        let first = try RecordingSession(root: root, context: context, trigger: .micActivity)
        var session: RecordingSession? = first
        var clock = first.startedAt
        var active = false
        var starts = 0
        var stopped: String?
        var waited: TimeInterval = 0
        let controller = AutoRecordController(
            settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in .init(active: active, names: [], families: [], allHolders: []) },
            now: { clock }, skips: { [] })
        controller.currentSession = { session }
        controller.stopRecording = { stopped = $0; waited = $1; session = nil }
        controller.startRecording = { _, _ in starts += 1 }
        if !calendar {
            clock.addTimeInterval(settings.minDuration)
            controller.tick()
        }
        let quiet = calendar ? AutoRecordController.calendarEndQuiet : settings.stopDelay
        clock = first.startedAt.addingTimeInterval(settings.minDuration + quiet + 1)
        if reason == "call-window-closed" {
            first.callWindow.end.observe(.seen, at: clock.addingTimeInterval(-9))
            for i in -8...0 { first.callWindow.end.observe(.missing, at: clock.addingTimeInterval(Double(i))) }
        }
        controller.tick()
        #expect(controller.countdown.pending?.reason == reason)
        active = true
        clock.addTimeInterval(5)
        controller.tick()
        #expect(stopped == reason)
        #expect(waited == 5)
        #expect(!AutoRecordController.shouldDiscard(
            trigger: first.trigger, reason: reason, duration: clock.timeIntervalSince(first.startedAt),
            settings: settings, countdownElapsed: waited))
        clock.addTimeInterval(settings.startDelay)
        controller.tick()
        #expect(starts == 1)
    }
}

@MainActor
struct WorkspaceStopTests {
    private func mic(_ ids: String...) -> MicActivityMonitor.Result {
        MicActivityMonitor.evaluate(processes: ids.map {
            AudioProcesses.Process(object: 1, pid: 100, bundleID: $0, name: "Call",
                                   runningInput: true, runningOutput: true)
        }, callApps: ["test.Browser", "test.Calls"])
    }

    @Test("Only system sleep ends an automatic session, and wake requires a fresh hold",
          arguments: [RecordingSession.Trigger.micActivity, .calendar, .manual])
    func sleepAndWake(_ trigger: RecordingSession.Trigger) throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let held = mic("test.Browser.helper.Renderer")
        let first = try RecordingSession(root: root, context: MeetingContext(meeting: nil, mic: held), trigger: trigger)
        var session: RecordingSession? = first
        var settings = Config.AutoRecordSettings()
        settings.maxDuration = 60
        var clock = first.startedAt.addingTimeInterval(settings.maxDuration)
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
                                              checkMic: { _ in held }, now: { clock }, skips: { [] })
        let center = NotificationCenter()
        let observers = AppController.observeWorkspace(center, autoRecord: controller)
        defer { for observer in observers { center.removeObserver(observer) } }
        var starts: [RecordingSession.Trigger] = []
        var stops: [String] = []
        controller.currentSession = { session }
        controller.startRecording = { trigger, _ in starts.append(trigger) }
        controller.stopRecording = { reason, elapsed in
            #expect(elapsed == 0)
            stops.append(reason)
            session = nil
        }
        controller.tick()
        #expect(controller.countdown.pending?.reason == "max-duration")
        center.post(name: NSWorkspace.screensDidSleepNotification, object: nil)
        #expect(stops.isEmpty)
        center.post(name: NSWorkspace.willSleepNotification, object: nil)
        if trigger == .manual {
            center.post(name: NSWorkspace.didWakeNotification, object: nil)
            #expect(stops.isEmpty)
            #expect(controller.countdown.pending?.reason == "max-duration")
            return
        }
        #expect(stops == ["system-sleep"])
        #expect(controller.countdown.pending == nil)
        #expect(!AutoRecordController.shouldDiscard(
            trigger: trigger, reason: "system-sleep", duration: 10, settings: settings))
        clock.addTimeInterval(600)
        controller.tick()
        clock.addTimeInterval(settings.startDelay)
        controller.tick()
        #expect(starts.isEmpty)
        center.post(name: NSWorkspace.didWakeNotification, object: nil)
        controller.tick()
        clock.addTimeInterval(settings.startDelay - 1)
        controller.tick()
        #expect(starts.isEmpty)
        clock.addTimeInterval(1)
        controller.tick()
        #expect(starts == [.micActivity])
    }

    @Test("Wake or two minutes of running ticks release transcription and restart detection",
          arguments: [false, true])
    func transcriptionAfterWake(missingWake: Bool) async {
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 0
        let held = mic("test.Browser")
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
                                              checkMic: { _ in held }, skips: { [] })
        var starts = 0
        controller.startRecording = { _, _ in starts += 1 }
        controller.willSleep()
        var started = false
        var ready = false
        let waiting = Task {
            started = true
            await controller.waitUntilAwake()
            ready = true
        }
        while !started { await Task.yield() }
        #expect(!ready)
        if missingWake {
            for _ in 0..<23 { controller.tick() }
            #expect(starts == 0)
        } else {
            controller.didWake()
        }
        controller.tick()
        #expect(starts == 1)
        if starts == 0 { controller.didWake() } // Release the waiter even if the fallback regresses.
        await waiting.value
        #expect(ready)
        controller.didWake()
        await controller.waitUntilAwake()
    }

    @Test("Only the original app quitting ends the call immediately",
          arguments: ["browser", "native", "manual", "no-holder", "handoff", "overlap", "unavailable", "replaced",
                      "web-stop", "pending-quit", "unlisted", "unlisted-overlap"])
    func callAppQuit(_ scenario: String) throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let settings = Config.AutoRecordSettings()
        let native = scenario == "native"
        let app = native ? "test.Calls2" : "test.Browser"
        let original = scenario == "no-holder" ? mic() : mic(native ? app : app + ".helper.Renderer")
        let trigger: RecordingSession.Trigger = scenario == "manual" ? .manual : native ? .micActivity : .calendar
        var session: RecordingSession? = try RecordingSession(
            root: root, context: MeetingContext(meeting: nil, mic: original), trigger: trigger)
        var sample = original
        var stops: [String] = []
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
                                              checkMic: { _ in sample }, skips: { [] })
        controller.currentSession = { session }
        controller.stopRecording = { reason, elapsed in
            #expect(elapsed == 0)
            stops.append(reason)
            session = nil
        }
        controller.tick()
        sample = mic()
        controller.applicationTerminated(app + ".helper.Renderer")
        controller.applicationTerminated(app + "Preview")
        controller.applicationTerminated("test.Calls")
        controller.tick() // A tab releasing the mic still goes through the usual timers.
        #expect(stops.isEmpty)
        switch scenario {
        case "browser": sample = original // A helper is still visible to Core Audio.
        case "handoff": sample = mic("test.Calls2")
        case "overlap": sample = mic(app, "test.BrowserPreview")
        case "unlisted":
            sample = mic("test.Other")
            #expect(!sample.active)
        case "unlisted-overlap": sample = mic(app, "test.Other")
        case "web-stop", "pending-quit":
            if scenario == "pending-quit" {
                sample = .unavailable
                controller.applicationTerminated(app)
            }
            controller.notePause()
            session?.pause()
        case "unavailable", "replaced": sample = .unavailable
        default: break
        }
        controller.applicationTerminated(app)
        if !sample.available {
            #expect(stops.isEmpty)
            if scenario == "replaced" { session = try RecordingSession(root: root, trigger: .micActivity) }
            sample = mic()
            controller.tick()
        }
        let ends = ["browser", "native", "unavailable"].contains(scenario)
        #expect(stops == (ends ? ["call-app-quit"] : []))
        #expect(controller.countdown.pending == nil)
    }

    @Test("A calendar start binds only the first active call app after the event starts")
    func calendarFirstMic() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root, trigger: .calendar)
        let settings = Config.AutoRecordSettings()
        var sample = MicActivityMonitor.Result.unavailable
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
                                              checkMic: { _ in sample })
        var stops: [String] = []
        controller.currentSession = { session }
        controller.stopRecording = { reason, _ in stops.append(reason) }
        controller.tick()
        sample = mic("test.Other")
        controller.tick()
        sample = mic("test.Browser.helper.Renderer")
        controller.tick()
        sample = mic("test.Calls2")
        controller.tick()
        sample = mic()
        controller.applicationTerminated("test.Calls2")
        #expect(stops.isEmpty)
        controller.applicationTerminated("test.Browser")
        #expect(stops == ["call-app-quit"])
    }

    @Test("App quit applies the minimum to the actual recording, with no trailing wait")
    func quitMinimum() {
        let settings = Config.AutoRecordSettings()
        #expect(AutoRecordController.shouldDiscard(trigger: .micActivity, reason: "call-app-quit",
                                                   duration: settings.minDuration - 1, settings: settings))
        #expect(!AutoRecordController.shouldDiscard(trigger: .micActivity, reason: "call-app-quit",
                                                    duration: settings.minDuration, settings: settings))
    }
}

/// When an automatic recording is thrown away instead of kept.
///
/// The rule is arithmetic, and the arithmetic was wrong for as long as it was
/// only ever evaluated inside the method that stops a session: every stop
/// reason has to wait out a quiet period before it can fire, so a recording
/// compared whole against the minimum was always longer than the minimum and
/// nothing was ever discarded (`.issues/008`). These are the cases that were
/// measured on real calls, plus one floor per reason.
struct AutoRecordTests {
    private let settings = Config.AutoRecordSettings()

    @Test("Automatic meeting minimum defaults to five minutes")
    func fiveMinuteDefault() {
        #expect(settings.minDuration == 300)
    }

    /// The case from the issue: nineteen seconds of Zoom, then ninety seconds
    /// of meetingcopilot waiting to be sure the call was over, kept as a 99-second
    /// recording with 29 MB of audio and nothing in it.
    ///
    /// The wait it was measured under is written here rather than taken from
    /// the defaults, which are now fifteen seconds: the point of the case is the
    /// arithmetic, and it should keep failing the way it failed then no matter
    /// what the default becomes.
    @Test("A nineteen-second join is thrown away despite the wait that follows it")
    func shortJoinIsDiscarded() {
        var measured = settings
        measured.stopDelay = 90

        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended", duration: 99, settings: measured))
    }

    @Test("A real meeting is kept")
    func realMeetingIsKept() {
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended", duration: 45 * 60, settings: settings))
    }

    /// If you pressed the button, nine seconds of it were nine seconds you
    /// meant. The guard is on the trigger, not on the reason, so it holds even
    /// when a manual recording happens to be stopped by one of the auto rules.
    @Test("A nine-second manual recording is kept")
    func manualIsNeverDiscarded() {
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .manual, reason: "manual", duration: 9, settings: settings))
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .manual, reason: "call-ended", duration: 9, settings: settings))
    }

    /// Each stop reason waits out a different quiet period, and each of those
    /// waits used to be enough on its own to push the recording past the
    /// minimum. One case per reason, at ten seconds of actual meeting.
    @Test("Every reason that ends by itself has its own wait taken out")
    func everyReasonHasItsFloorRemoved() {
        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended",
            duration: settings.stopDelay + 10, settings: settings))
        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "silence",
            duration: settings.silenceStop + 10, settings: settings))
        #expect(AutoRecordController.shouldDiscard(
            trigger: .calendar, reason: "calendar-event-ended",
            duration: AutoRecordController.calendarEndQuiet + 10, settings: settings))
    }

    /// The same three waits, with a meeting long enough to keep on the other
    /// side of them — so the subtraction cannot be mistaken for "discard
    /// anything that ended by itself".
    @Test("A long enough meeting survives every reason")
    func longEnoughMeetingsSurviveEveryReason() {
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended",
            duration: settings.stopDelay + 20 * 60, settings: settings))
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "silence",
            duration: settings.silenceStop + 20 * 60, settings: settings))
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .calendar, reason: "calendar-event-ended",
            duration: AutoRecordController.calendarEndQuiet + 20 * 60, settings: settings))
    }

    /// "Shorter than" is what the setting says, so a meeting of exactly the
    /// minimum is kept and one second less is not.
    @Test("The minimum itself is kept and a second under it is not")
    func boundaryIsExclusive() {
        let minimum = settings.stopDelay + AutoStopCountdown.duration + settings.minDuration
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended",
            duration: minimum, settings: settings, countdownElapsed: AutoStopCountdown.duration))
        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended",
            duration: minimum - 1, settings: settings, countdownElapsed: AutoStopCountdown.duration))
    }

    @Test(arguments: [5.0, 120.0])
    func windowStopSubtractsActualWait(_ elapsed: TimeInterval) {
        let minimum = settings.minDuration + 8 + elapsed
        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-window-closed", duration: minimum - 1,
            settings: settings, countdownElapsed: elapsed))
        #expect(!AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-window-closed", duration: minimum,
            settings: settings, countdownElapsed: elapsed))
    }

    /// "app-quit" and "max-duration" say only that we stopped the recording,
    /// which is no evidence about whether a meeting was happening. Discarding
    /// on those threw away the first fifteen seconds of a genuine call that
    /// started while meetingcopilot was being reinstalled.
    @Test("A recording we ended ourselves is never discarded")
    func reasonsWeChoseAreKept() {
        for reason in ["app-quit", "max-duration", "manual", "no-call-audio"] {
            #expect(!AutoRecordController.shouldDiscard(
                trigger: .micActivity, reason: reason, duration: 5, settings: settings))
        }
    }

    /// The waits are settings, not constants, so someone who lengthens the
    /// stop delay does not thereby start keeping short joins again.
    @Test("A tuned stop delay comes out of the length in the same way")
    func waitsFollowTheSettings() {
        var patient = Config.AutoRecordSettings()
        patient.stopDelay = 300

        #expect(AutoRecordController.shouldDiscard(
            trigger: .micActivity, reason: "call-ended", duration: 310, settings: patient))
        #expect(AutoRecordController.trailingQuiet(for: "call-ended", settings: patient) == 300)
        #expect(AutoRecordController.trailingQuiet(for: "app-quit", settings: patient) == nil)
    }
}

/// 2026.11.08: a browser kept the mic after a call, room noise kept the mic
/// track "speaking", and an empty room was recorded for 4.8 hours. No call
/// audio for the silence window ends an automatic recording on its own.
struct NoCallAudioStopTests {
    private let settings = Config.AutoRecordSettings()
    private var window: TimeInterval { settings.silenceStop }

    @Test("Mic noise with silent call audio stops an automatic recording")
    func roomNoiseStops() {
        for trigger in [RecordingSession.Trigger.micActivity, .calendar] {
            #expect(AutoRecordController.backstopStop(
                trigger: trigger, levelsMeasurable: true,
                micQuietFor: 1, farEndQuietFor: window + 1, settings: settings) == "no-call-audio")
            #expect(AutoRecordController.backstopStop(
                trigger: trigger, levelsMeasurable: true,
                micQuietFor: 1, farEndQuietFor: window - 1, settings: settings) == nil)
        }
    }

    @Test("A paused automatic recording is not stopped for missing call audio")
    func pausedKeepsGoing() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, paused: true,
            micQuietFor: 1, farEndQuietFor: window + 1, settings: settings) == nil)
    }

    @Test("A manual recording is never stopped for missing call audio")
    func manualNeverStops() {
        #expect(AutoRecordController.backstopStop(
            trigger: .manual, levelsMeasurable: true,
            micQuietFor: 1, farEndQuietFor: 5 * 3600, settings: settings) == nil)
    }

    @Test("Call audio keeps an automatic recording running")
    func callAudioKeepsRunning() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true,
            micQuietFor: 5 * 3600, farEndQuietFor: 1, settings: settings) == nil)
    }

    @Test("A stalled call-audio capture is an outage, not the end of the call")
    func stalledCaptureDoesNotStop() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callTrackStalled: true,
            micQuietFor: 1, farEndQuietFor: 5 * 3600, settings: settings) == nil)
    }

    @Test("Recovery protects only while retries remain and for at most two silence windows")
    func recoveryIsBounded() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, pendingRecoveryAttempts: 2,
            micQuietFor: 1, farEndQuietFor: 2 * window, settings: settings) == nil)
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, pendingRecoveryAttempts: 2,
            micQuietFor: 1, farEndQuietFor: 2 * window + 1, settings: settings) == "no-call-audio")
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, pendingRecoveryAttempts: 3,
            micQuietFor: 1, farEndQuietFor: window + 1, settings: settings) == "no-call-audio")
        // A browser can hold both the mic and a silent output after the call. Room noise isn't speech.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, pendingRecoveryAttempts: 3,
            callAppHasOutput: true, callAppHoldsMic: true, micQuietFor: 1,
            farEndQuietFor: 2 * window + 1, settings: settings) == "no-call-audio")
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, pendingRecoveryAttempts: 2,
            micQuietFor: window + 1, farEndQuietFor: 7 * window, settings: settings) == "silence")
    }

    @Test("A bound event protects mic speech without live recognition or app output only while running")
    func speakingDuringEvent() {
        for trigger in [RecordingSession.Trigger.micActivity, .calendar] {
            #expect(AutoRecordController.backstopStop(
                trigger: trigger, levelsMeasurable: true, eventInProgress: true,
                micQuietFor: 1, farEndQuietFor: 7 * window, settings: settings) == nil)
            #expect(AutoRecordController.backstopStop(
                trigger: trigger, levelsMeasurable: true, eventInProgress: false,
                micQuietFor: 1, farEndQuietFor: 7 * window, settings: settings) == "no-call-audio")
            #expect(AutoRecordController.backstopStop(
                trigger: trigger, levelsMeasurable: true, eventInProgress: true,
                micQuietFor: window + 1, farEndQuietFor: 7 * window, settings: settings) == "silence")
        }
    }

    /// MEETONTRACK-138: a browser holds a silent output stream open after the
    /// call. Running output buys a recovery window, not the duration ceiling.
    @Test("Call-app output without sound defers the stop by one window, not forever")
    func lingeringOutputIsBounded() {
        // A short glitch within the bound: the tap may be recovering.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micQuietFor: 1, farEndQuietFor: window + 1, settings: settings) == nil)
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micQuietFor: 1, farEndQuietFor: 2 * window, settings: settings) == nil)
        // Past the bound the open stream no longer counts as evidence.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micQuietFor: 1, farEndQuietFor: 2 * window + 1, settings: settings) == "no-call-audio")
        // Manual and paused recordings stay untouched past the bound.
        #expect(AutoRecordController.backstopStop(
            trigger: .manual, levelsMeasurable: true, callAppHasOutput: true,
            micQuietFor: 1, farEndQuietFor: 5 * 3600, settings: settings) == nil)
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true, paused: true,
            micQuietFor: 1, farEndQuietFor: 5 * 3600, settings: settings) == nil)
    }

    /// MEETONTRACK-207: the call-audio track went silent mid-call while the
    /// call app kept playing and you kept presenting; the recording stopped
    /// as "no call audio" with you mid-sentence.
    @Test("A far end lost mid-call does not stop a recording while you are still speaking")
    func farEndLostWhileSpeaking() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: 5, callAppHoldsMic: true, micQuietFor: 1,
            farEndQuietFor: 2 * window + 180, settings: settings) == nil)
        // A browser that let go of the mic is not a call any more.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: 5, micQuietFor: 1, farEndQuietFor: 2 * window + 180,
            settings: settings) == "no-call-audio")
        // Bounded: talk near a browser that never let go still ends it.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: 5, callAppHoldsMic: true, micQuietFor: 1,
            farEndQuietFor: 6 * window + 1, settings: settings) == "no-call-audio")
        // Once you stop speaking the usual rule applies again.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: window + 1, callAppHoldsMic: true, micQuietFor: 1,
            farEndQuietFor: 2 * window + 180,
            settings: settings) == "no-call-audio")
        // Room noise is level without words: it holds nothing (MEETONTRACK-137).
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: nil, micQuietFor: 1, farEndQuietFor: 2 * window + 1,
            settings: settings) == "no-call-audio")
        // Without the call app playing, your words alone do not hold it.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true,
            micSpeechQuietFor: 5, callAppHoldsMic: true, micQuietFor: 1, farEndQuietFor: window + 1,
            settings: settings) == "no-call-audio")
        // Silence on both tracks still ends it.
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true, callAppHasOutput: true,
            micSpeechQuietFor: 5, micQuietFor: window + 1, farEndQuietFor: window + 1,
            settings: settings) == "silence")
    }

    @Test("A new or growing microphone line counts as speech; a repeat does not")
    @MainActor
    func liveMicSpeechMark() throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root, trigger: .micActivity)
        let t0 = Date(timeIntervalSince1970: 1_000)
        session.noteLiveMicSpeech(nil, now: t0)
        #expect(session.lastMicSpeechAt == nil)
        session.noteLiveMicSpeech("10|hello", now: t0)
        session.noteLiveMicSpeech("10|hello", now: t0.addingTimeInterval(60))
        #expect(session.lastMicSpeechAt == t0)
        session.noteLiveMicSpeech("10|hello there", now: t0.addingTimeInterval(90))
        #expect(session.lastMicSpeechAt == t0.addingTimeInterval(90))
    }

    @Test("Both tracks silent is still reported as silence, and unmeasurable levels stop nothing")
    func silenceAndUnmeasurable() {
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: true,
            micQuietFor: window + 1, farEndQuietFor: window + 1, settings: settings) == "silence")
        #expect(AutoRecordController.backstopStop(
            trigger: .micActivity, levelsMeasurable: false,
            micQuietFor: window + 1, farEndQuietFor: window + 1, settings: settings) == nil)
    }

    /// The app that defeated "call-ended" still holds the mic after a backstop
    /// stop; the controller must not start the same recording again.
    @Test("A backstop stop does not restart while the app still holds the mic")
    @MainActor
    func backstopDoesNotRearm() throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        var session: RecordingSession? = try RecordingSession(root: root, trigger: .micActivity)
        var clock = Date()
        var stops: [String] = []
        var starts = 0
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 0
        let controller = AutoRecordController(
            settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in
                MicActivityMonitor.Result(
                    active: true, names: ["Google Chrome"], families: ["com.google.Chrome"],
                    allHolders: ["Google Chrome"])
            },
            now: { clock }, skips: { [] }, notifyMicrophoneMissing: {})
        controller.currentSession = { session }
        controller.stopRecording = { reason, _ in stops.append(reason); session = nil }
        controller.startRecording = { _, _ in starts += 1 }

        controller.tick()
        clock.addTimeInterval(settings.silenceStop + 5)
        controller.tick()
        #expect(stops.isEmpty)
        clock.addTimeInterval(120)
        controller.tick()
        #expect(stops == ["silence"])
        for _ in 0..<12 {
            clock.addTimeInterval(5)
            controller.tick()
        }
        #expect(starts == 0)
    }

    @MainActor
    private final class CalendarStub: AutoRecordCalendar {
        var events: [CalendarWatcher.Meeting] = []
        func justStarted(now: Date, window: TimeInterval) -> [CalendarWatcher.Meeting] { events }
        func bestMatch(for date: Date) -> CalendarWatcher.Meeting? { events.first }
    }

    @Test("A slow mic query preserves the start countdown and only three in a row warn")
    @MainActor
    func unavailableMicSample() {
        var clock = Date()
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 10
        let active = MicActivityMonitor.Result(active: true, names: ["Chrome"], families: ["com.google.Chrome"],
                                               allHolders: ["Chrome"])
        var mic = MicActivityMonitor.Result.unavailable
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
                                              checkMic: { _ in mic }, now: { clock }, skips: { [] })
        var starts: [RecordingSession.Trigger] = []
        controller.startRecording = { trigger, _ in starts.append(trigger) }
        func tick(_ sample: MicActivityMonitor.Result) {
            mic = sample
            clock.addTimeInterval(5)
            controller.tick()
        }
        let ready = controller.lastDecision
        tick(.unavailable)
        tick(.unavailable)
        #expect(controller.lastDecision == ready)
        tick(.unavailable)
        #expect(controller.lastDecision == localised("Can’t check microphone activity. Start recording manually.",
                                                      "Не удаётся проверить активность микрофона. Начните запись вручную."))
        tick(active)
        let counting = controller.lastDecision
        tick(.unavailable)
        #expect(controller.lastDecision == counting)
        #expect(starts.isEmpty)
        tick(active)
        #expect(starts == [.micActivity])
    }

    @Test("A failed start retries the same calendar event or held Chrome mic", arguments: [true, false])
    @MainActor
    func retryFailedStart(calendarOnly: Bool) {
        var clock = Date()
        var settings = Config.AutoRecordSettings()
        settings.calendar = calendarOnly
        settings.micActivity = !calendarOnly
        settings.startDelay = 5
        let calendar = CalendarStub()
        calendar.events = [.init(id: "A", title: "Call", start: clock, end: clock.addingTimeInterval(600),
                                 attendees: [], remoteAttendees: [], link: nil, looksLikeCall: true)]
        var mic = MicActivityMonitor.Result(active: true, names: ["Chrome"], families: ["com.google.Chrome"],
                                            allHolders: ["Chrome"])
        let controller = AutoRecordController(settings: settings, calendar: calendar, loadSettings: { settings },
                                              checkMic: { _ in mic }, now: { clock }, skips: { [] })
        var starts: [RecordingSession.Trigger] = []
        controller.startRecording = { trigger, _ in starts.append(trigger) }
        controller.tick()
        clock.addTimeInterval(5)
        controller.tick()
        let expected: RecordingSession.Trigger = calendarOnly ? .calendar : .micActivity
        #expect(starts == [expected])
        controller.noteStartFailure()
        clock.addTimeInterval(5)
        controller.tick()
        #expect(starts == [expected])
        clock.addTimeInterval(25)
        controller.tick()
        #expect(starts == [expected, expected])
        controller.noteManualStop()
        mic = .unavailable
        clock.addTimeInterval(60)
        controller.tick()
        clock.addTimeInterval(60)
        controller.tick()
        mic = .init(active: true, names: ["Chrome"], families: ["com.google.Chrome"], allHolders: ["Chrome"])
        controller.tick()
        clock.addTimeInterval(10)
        controller.tick()
        #expect(starts.count == 2)
    }

    @Test(arguments: ["output", "missed-sample", "calendar", "manual", "max-duration", "skip"])
    @MainActor
    func restartWithHeldMic(_ scenario: String) throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        var settings = Config.AutoRecordSettings()
        settings.calendar = true
        settings.startDelay = 10
        var clock = Date()
        var output = true
        var available = true
        var session: RecordingSession?
        var starts: [RecordingSession.Trigger] = []
        var skipped: [SkipRecording.Call] = []
        let calendar = CalendarStub()
        func event(_ id: String) -> CalendarWatcher.Meeting {
            .init(id: id, title: id, start: clock, end: clock.addingTimeInterval(3600),
                  attendees: [], remoteAttendees: [], link: nil, looksLikeCall: true)
        }
        calendar.events = [event("first")]
        let controller = AutoRecordController(
            settings: settings, calendar: calendar, loadSettings: { settings },
            checkMic: { _ in
                available ? .init(active: true, names: ["Chrome"], families: ["com.google.Chrome"],
                                  allHolders: ["Chrome"], hasOutput: output) : .unavailable
            },
            now: { clock }, skips: { skipped }, notifyMicrophoneMissing: {})
        controller.currentSession = { session }
        controller.startRecording = { trigger, _ in starts.append(trigger) }
        controller.stopRecording = { _, _ in session = nil }
        controller.tick()
        #expect(starts == [.calendar])
        session = try RecordingSession(root: root, trigger: .calendar)
        if scenario == "missed-sample" {
            controller.tick()
            let recording = controller.lastDecision
            available = false
            controller.tick()
            #expect(controller.lastDecision == recording)
            available = true
        }
        if scenario == "manual" {
            controller.noteManualStop()
            session = nil
        } else {
            clock.addTimeInterval((scenario == "max-duration" ? settings.maxDuration : settings.silenceStop) + 5)
            controller.tick()
            #expect(session != nil)
            clock.addTimeInterval(120)
            controller.tick()
            #expect(session == nil)
        }
        if scenario == "skip" {
            skipped = [.init(start: clock, end: clock.addingTimeInterval(40))]
        }
        func tick(_ seconds: TimeInterval, sound: Bool) {
            output = sound
            clock.addTimeInterval(seconds)
            controller.tick()
        }
        tick(30, sound: true)
        tick(15, sound: true)
        #expect(starts == [.calendar])
        let restartFromMic = scenario == "output" || scenario == "missed-sample"
        if !restartFromMic { calendar.events.append(event("second")) }
        if scenario == "calendar" {
            tick(15, sound: true)
            #expect(starts == [.calendar, .calendar])
            return
        }
        tick(5, sound: false)
        tick(5, sound: true)
        tick(5, sound: false)
        tick(5, sound: true)
        available = scenario != "missed-sample"
        tick(5, sound: true)
        available = true
        #expect(starts == [.calendar])
        tick(5, sound: true)
        #expect(starts == (restartFromMic ? [.calendar, .micActivity] : [.calendar]))
    }

    @Test("A solo calendar block at the same hour does not name a recording")
    func testSoloCalendarBlockDoesNotNameARecording() {
        func event(_ title: String, call: Bool) -> CalendarWatcher.Meeting {
            CalendarWatcher.Meeting(
                id: title, title: title, start: Date(), end: Date().addingTimeInterval(3600),
                attendees: [], remoteAttendees: [], link: nil, looksLikeCall: call)
        }
        let fixture = event("Home - Away [league]", call: false)
        #expect(CalendarWatcher.callEvent(among: [fixture]) == nil)
        #expect(
            CalendarWatcher.callEvent(among: [fixture, event("Weekly sync", call: true)])?.title
                == "Weekly sync")
        // A regional Zoom join link (us05web.zoom.com/j/...) is a call too.
        #expect(CalendarWatcher.conferenceMarkers.contains { "https://us05web.zoom.com/j/8812".contains($0) })
    }

    @Test("An event marked free with no call link is not a call; with a link it is (MEETONTRACK-212)")
    func testFreeEventWithoutLinkIsNotACall() {
        // A recurring home visit booked by someone else: other people, free, no link.
        #expect(!CalendarWatcher.looksLikeCall(hasOthers: true, text: "Home visit", free: true))
        #expect(CalendarWatcher.looksLikeCall(hasOthers: true, text: "https://meet.google.com/abc-defg-hij", free: true))
        #expect(CalendarWatcher.looksLikeCall(hasOthers: true, text: "Office", free: false))
        #expect(!CalendarWatcher.looksLikeCall(hasOthers: false, text: "Dentist", free: false))
    }

    @Test("A call the person chose not to record does not start on its own")
    @MainActor
    func testSkippedCallDoesNotAutoStart() {
        for skip in [true, false] {
            var clock = Date(timeIntervalSince1970: 1_800_000_000)
            var starts = 0
            var settings = Config.AutoRecordSettings()
            settings.startDelay = 10
            let controller = AutoRecordController(
                settings: settings, calendar: nil, loadSettings: { settings },
                checkMic: { _ in
                    MicActivityMonitor.Result(
                        active: true, names: ["zoom.us"], families: ["us.zoom.xos"], allHolders: ["zoom.us"])
                },
                now: { clock },
                skips: { skip ? [SkipRecording.Call(start: clock, end: clock.addingTimeInterval(30 * 60))] : [] },
                notifyMicrophoneMissing: {})
            controller.startRecording = { _, _ in starts += 1 }

            controller.tick()
            clock.addTimeInterval(settings.startDelay + 5)
            controller.tick()

            #expect(starts == (skip ? 0 : 1))
            if skip {
                #expect(controller.lastDecision
                    == localised("skipped: chosen in MeetOnTrack", "пропуск: выбрано в MeetOnTrack"))
            }
        }
    }

    @Test("An automatic start without microphone access notifies once and still records")
    @MainActor
    func testDeniedMicrophoneNotifiesOnAutoStart() {
        for state in [RecordingSession.MicStart.denied, .started] {
            var clock = Date(timeIntervalSince1970: 1_800_000_000)
            var starts = 0
            var notices = 0
            var settings = Config.AutoRecordSettings()
            settings.startDelay = 10
            let controller = AutoRecordController(
                settings: settings, calendar: nil, loadSettings: { settings },
                checkMic: { _ in
                    MicActivityMonitor.Result(
                        active: true, names: ["zoom.us"], families: ["us.zoom.xos"], allHolders: ["zoom.us"])
                },
                now: { clock },
                skips: { [] },
                notifyMicrophoneMissing: { notices += 1 })
            controller.startRecording = { _, _ in starts += 1 }

            controller.tick()
            clock.addTimeInterval(settings.startDelay + 5)
            controller.tick()
            controller.noteMicrophoneStart(state)

            #expect(starts == 1)
            #expect(notices == (state == .denied ? 1 : 0))
        }
    }

    @Test("A skipped call stays skipped while it runs over, and the next hold records")
    @MainActor
    func testSkippedCallStaysSkippedWhileItRunsOver() {
        let start = Date(timeIntervalSince1970: 1_800_000_000)
        let end = start.addingTimeInterval(30 * 60)
        var clock = start.addingTimeInterval(-2 * 60)
        var active = true
        var starts = 0
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 10
        settings.stopDelay = 15
        let controller = AutoRecordController(
            settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in
                MicActivityMonitor.Result(
                    active: active, names: active ? ["zoom.us"] : [], families: active ? ["us.zoom.xos"] : [],
                    allHolders: active ? ["zoom.us"] : [])
            },
            now: { clock },
            skips: { [SkipRecording.Call(start: start, end: end)] },
            notifyMicrophoneMissing: {})
        controller.startRecording = { _, _ in starts += 1 }

        while clock <= end.addingTimeInterval(10 * 60) {
            controller.tick()
            clock.addTimeInterval(5)
        }
        #expect(starts == 0)

        active = false
        for _ in 0..<5 {
            controller.tick()
            clock.addTimeInterval(5)
        }
        active = true
        for _ in 0..<3 {  // held for exactly startDelay on the third tick; no session is faked, so stop there
            controller.tick()
            clock.addTimeInterval(5)
        }
        #expect(starts == 1)
    }

    @Test("Undo in MeetOnTrack lifts an active skip; a new end for the same call keeps it")
    @MainActor
    func testUndoLiftsActiveSkip() {
        let start = Date(timeIntervalSince1970: 1_800_000_000)
        var clock = start.addingTimeInterval(-2 * 60)
        var stored: [SkipRecording.Call]? = [SkipRecording.Call(start: start, end: start.addingTimeInterval(30 * 60))]
        var starts = 0
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 10
        let controller = AutoRecordController(
            settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in
                MicActivityMonitor.Result(
                    active: true, names: ["zoom.us"], families: ["us.zoom.xos"], allHolders: ["zoom.us"])
            },
            now: { clock },
            skips: { stored },
            notifyMicrophoneMissing: {})
        controller.startRecording = { _, _ in starts += 1 }

        for _ in 0..<4 {
            controller.tick()
            clock.addTimeInterval(5)
        }
        #expect(starts == 0)
        // The server ends the skip earlier (a call booked after it): the same call, still skipped.
        stored = [SkipRecording.Call(start: start, end: clock)]
        controller.tick()
        clock.addTimeInterval(5)
        #expect(starts == 0)
        // The file cannot be read for a moment: that is not an Undo, the skip holds.
        stored = nil
        controller.tick()
        clock.addTimeInterval(5)
        #expect(starts == 0)
        // Undo removes the call from the file: the call app still holds the mic, and recording starts.
        stored = []
        controller.tick()
        #expect(starts == 1)
    }

    @Test("The skip file covers a call from five minutes before it starts until it ends")
    func testSkipFileWindow() throws {
        let folder = FileManager.default.temporaryDirectory
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: folder) }
        let url = folder.appendingPathComponent("skip-recording.json")
        // 09:00+01:00 is 08:00 UTC, the same instant as `start`.
        try Data(#"""
            {"version": 1, "calls": [{"key": "2027-01-15T09:00:00+01:00|Pilot review", "event_id": "",
              "start": "2027-01-15T09:00:00+01:00", "end": "2027-01-15T09:30:00+01:00"}]}
            """#.utf8).write(to: url)
        let start = Date(timeIntervalSince1970: 1_800_000_000)

        #expect(!SkipRecording.covers(start.addingTimeInterval(-6 * 60), at: url))
        #expect(SkipRecording.covers(start.addingTimeInterval(-4 * 60), at: url))
        #expect(SkipRecording.covers(start.addingTimeInterval(30 * 60 - 1), at: url))
        #expect(!SkipRecording.covers(start.addingTimeInterval(30 * 60), at: url))

        #expect(SkipRecording.calls(at: url) == [SkipRecording.Call(start: start, end: start.addingTimeInterval(30 * 60))])
        try Data("not json".utf8).write(to: url)
        #expect(!SkipRecording.covers(start, at: url))
        #expect(SkipRecording.calls(at: url) == nil)  // unreadable is not "no skips"
        #expect(!SkipRecording.covers(start, at: folder.appendingPathComponent("missing.json")))
        #expect(SkipRecording.calls(at: folder.appendingPathComponent("missing.json")) == [])
    }
}

@MainActor
struct ManualStopAutoRecordTests {
    private final class Clock {
        var date = Date(timeIntervalSince1970: 1_800_000_000)
    }

    private func controller(
        clock: Clock,
        micActive: @escaping () -> Bool,
        onStart: @escaping () -> Void
    ) -> AutoRecordController {
        var settings = Config.AutoRecordSettings()
        settings.startDelay = 0
        settings.stopDelay = 15
        let controller = AutoRecordController(
            settings: settings,
            calendar: nil,
            loadSettings: { settings },
            checkMic: { _ in
                MicActivityMonitor.Result(
                    active: micActive(),
                    names: micActive() ? ["zoom.us"] : [],
                    families: micActive() ? ["us.zoom.xos"] : [],
                    allHolders: micActive() ? ["zoom.us"] : []
                )
            },
            now: { clock.date },
            skips: { [] },
            notifyMicrophoneMissing: {}
        )
        controller.startRecording = { _, _ in onStart() }
        return controller
    }

    @Test("A manual stop does not expire while the same call stays active")
    func manualStopDoesNotExpireDuringCall() {
        let clock = Clock()
        var starts = 0
        let controller = controller(clock: clock, micActive: { true }) { starts += 1 }

        controller.noteManualStop()
        clock.date.addTimeInterval(60 * 60)
        controller.tick()

        #expect(starts == 0)
    }

    @Test("Automatic recording rearms after the manually stopped call ends")
    func manualStopRearmsAfterCallEnds() {
        let clock = Clock()
        var active = true
        var starts = 0
        let controller = controller(clock: clock, micActive: { active }) { starts += 1 }

        controller.noteManualStop()
        active = false
        controller.tick()
        clock.date.addTimeInterval(16)
        controller.tick()
        active = true
        controller.tick()

        #expect(starts == 1)
    }
}
