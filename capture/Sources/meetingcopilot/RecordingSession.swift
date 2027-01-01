@preconcurrency import AVFoundation
import Darwin
import Foundation
import os.lock

/// A session that is being recorded, as far as the filesystem can tell: the
/// folder, the process that claimed it, and when it started. `ownerIsAlive`
/// separates the two things an in-progress manifest can mean — a recording
/// happening right now, or one a crash left behind.
struct RecordingInProgress: Sendable {
    let dir: URL
    let pid: Int32
    /// Nil only when the manifest was written by something that did not put a
    /// readable `started` in it; every version of meetingcopilot does.
    let started: Date?
    let ownerIsAlive: Bool
}

/// One meeting recording: a timestamped folder holding two independent tracks
/// (mic = you, system = them) plus a meta.json written on clean stop. Tracks
/// are separate on purpose — speech models do better on clean single-source
/// audio, and two tracks give free two-party diarization.
@MainActor
final class RecordingSession {
    /// Manual recordings are never discarded and only the duration limit can end one automatically.
    enum Trigger: String {
        case manual
        case micActivity = "mic-activity"
        case calendar
    }

    let dir: URL
    let startedAt = Date()
    /// What we knew about the meeting when it started: calendar title, the app
    /// holding the microphone, attendees, link. Shapes the folder name and
    /// most of meta.json.
    let context: MeetingContext
    /// A calendar recording can start before the call app opens its mic.
    lazy var micAppIDs = context.micAppIDs
    let trigger: Trigger
    let callWindow = CallWindowMonitor()

    func updateCallWindow() {
        guard !stopped else { return }
        callWindow.update(families: tapFamilies, enabled: Config.readCallWindow(), paused: isPaused)
    }

    var title: String? { context.title }

    private let mic = MicRecorder()
    private let system = SystemAudioRecorder()

    typealias LiveAudioSink = LiveAudioBufferRelay.Sink

    /// Written at start, removed on clean stop. Its presence in a folder with
    /// no meta.json is what tells the next launch "this session was
    /// interrupted" — without it, a crash leaves perfectly good CAF files that
    /// nothing ever looks at again, because the transcription queue only
    /// considers folders that have a meta.json (upstream issue #8).
    /// Nonisolated because `inProgress(root:)` reads it from the command line,
    /// where there is no main actor to be on.
    nonisolated private static let manifestFile = ".recording.json"

    // Track-liveness watchdog. Both .caf files grow continuously while their
    // capture is healthy; a track whose file freezes mid-session (a call app
    // reconfiguring the input device, a died tap — anything) is a recording
    // silently going wrong, and the user should hear about it now, not after
    // the meeting (2026.07.28: a 19min call yielded a 1.7s mic track with no
    // visible symptom until the transcript came out one-sided).
    private var stallWatchdog: Timer?
    private var watchdog: Timer?
    private var trackSize: [String: Int64] = [:]
    private var trackLastGrew: [String: Date] = [:]
    private var trackStalled: Set<String> = []
    /// Tracks that stalled at any point, recorded in meta.json so a one-sided
    /// transcript can be explained afterwards rather than puzzled over.
    private var trackEverStalled: Set<String> = []
    private static let watchdogInterval: TimeInterval = 15
    private static let stallThreshold: TimeInterval = 45

    /// Bundle-id families the system tap is following. Starts as whatever
    /// held the mic when recording began and grows if another call app joins
    /// mid-session — clicking a Zoom link from a browser call, say.
    private var tapFamilies: [String]
    private var farEndWarningShown = false

    /// Total time spent paused, so meta.json can say how much of the session
    /// is deliberate silence.
    private var pausedFor: TimeInterval = 0
    private var pausedSince: Date?

    private static let folderFormat: DateFormatter = {
        let f = DateFormatter()
        f.dateFormat = "yyyy.MM.dd-HHmm"
        f.locale = Locale(identifier: "en_US_POSIX")
        return f
    }()

    /// Create the session folder under `root` (yyyy.MM.dd-HHmm, plus the
    /// meeting title when we know it, suffixed on collision) without starting
    /// capture yet. The timestamp stays the prefix so folders keep sorting
    /// chronologically — the transcription queue relies on that.
    init(
        root: URL,
        context: MeetingContext = .empty,
        trigger: Trigger = .manual
    ) throws {
        self.context = context
        self.trigger = trigger
        self.tapFamilies = context.appFamilies

        var base = Self.folderFormat.string(from: startedAt)
        if let suffix = context.folderSuffix {
            base += " " + suffix
        }
        var candidate = root.appendingPathComponent(base, isDirectory: true)
        var n = 2
        while FileManager.default.fileExists(atPath: candidate.path) {
            candidate = root.appendingPathComponent("\(base)-\(n)", isDirectory: true)
            n += 1
        }
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        try FileManager.default.createDirectory(
            at: candidate, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        dir = candidate
    }

    /// MEETONTRACK-308: check the recording markers and chmod the same open directory, even if renamed.
    nonisolated static func protectExistingSessions(root: URL) {
        let flags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC
        let parent = open(root.path, flags)
        guard parent >= 0 else { return }
        defer { close(parent) }
        guard let names = try? FileManager.default.contentsOfDirectory(atPath: root.path) else { return }
        for name in names {
            let dir = openat(parent, name, flags)
            guard dir >= 0 else { continue }
            defer { close(dir) }
            var info = stat()
            guard fstat(dir, &info) == 0, info.st_mode & 0o7777 != 0o700 else { continue }
            for marker in ["meta.json", manifestFile] {
                let fd = openat(dir, marker, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
                guard fd >= 0 else { continue }
                defer { close(fd) }
                // A user-selected root can contain unrelated meta.json files.
                guard fstat(fd, &info) == 0, info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG),
                      let data = try? FileHandle(fileDescriptor: fd, closeOnDealloc: false).readToEnd(),
                      let meta = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                      let files = meta["files"] as? [String: String],
                      files["mic"] != nil || files["system"] != nil else { continue }
                fchmod(dir, 0o700)
                break
            }
        }
    }

    /// How the microphone half of a session started.
    enum MicStart: Equatable, Sendable {
        case started
        /// No microphone grant: only the far end is recorded.
        case denied
        case failed(String)
        /// The start did not return within the watchdog. It keeps running in
        /// the background and is adopted if it finishes while still wanted.
        case timedOut
    }

    /// The microphone half's state, owned by the main actor. Until it is
    /// `.running` nothing on the main thread touches the recorder, because
    /// its start may still be in flight on another thread.
    private enum MicState { case starting, running, notRunning(MicStart) }
    private var micState = MicState.starting
    private var stopped = false
    /// `stopped`, readable from the thread that starts the microphone: a grant
    /// given after Stop must not open a track nobody will finalize.
    private nonisolated let halted = HaltFlag()
    /// A microphone start that outlived the watchdog was adopted after all.
    var onMicrophoneAdopted: (() -> Void)?
    private(set) var systemRunning = false

    var hasAudio: Bool { mic.wroteAudio || system.wroteAudio }

    /// MEETONTRACK-185. Neither grant may hold up capture of the other track.
    func start() async -> MicStart {
        let scope: SystemAudioRecorder.Scope =
            (Config.systemAudioScope() == "app" && !tapFamilies.isEmpty) ? .apps(tapFamilies) : .everything
        let url = dir.appendingPathComponent("system.caf")
        return await start(
            timeout: CaptureStart.timeout,
            status: { AVCaptureDevice.authorizationStatus(for: .audio) },
            openTap: { try $0.start(writingTo: url, scope: scope) })
    }

    func start(timeout: TimeInterval, status: @escaping @Sendable () -> AVAuthorizationStatus,
               openTap: @escaping @Sendable (SystemAudioRecorder) throws -> Void) async -> MicStart {
        writeManifest()
        let deadline = ContinuousClock.now + .seconds(timeout)
        async let microphone = startMicrophone(status: status, timeout: timeout)
        await startSystem(timeout: timeout, openTap: openTap)
        let result = await microphone
        while !stopped && CaptureStart.waiting(
            audioWritten: hasAudio, driverStarted: systemRunning || microphoneRunning,
            expired: ContinuousClock.now >= deadline
        ) {
            try? await Task.sleep(for: .milliseconds(50))
        }
        if !stopped && hasAudio { watchTracks() }
        return result
    }

    private func watchSystem() {
        guard stallWatchdog == nil else { return }
        stallWatchdog = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.system.checkStall() }
        }
    }

    private func watchTracks() {
        if systemRunning { watchSystem() }
        watchdog = Timer.scheduledTimer(
            withTimeInterval: Self.watchdogInterval, repeats: true
        ) { [weak self] _ in
            // Same idiom as AppController's elapsed-time ticker: the timer
            // fires on the main run loop, so promote that to the type system
            // rather than capturing non-Sendable state across a boundary.
            MainActor.assumeIsolated { self?.checkTrackLiveness() }
        }
    }

    private func startSystem(timeout: TimeInterval,
                             openTap: @escaping @Sendable (SystemAudioRecorder) throws -> Void) async {
        let result = await CaptureStart.bounded(timeout: timeout, late: { [weak self, system] (result: MicStart) in
            guard result == .started else { system.seal(); return }
            Task { @MainActor in
                guard let self, !self.stopped else {
                    Thread.detachNewThread { system.stop() }
                    return
                }
                self.systemRunning = true
                self.watchSystem()
                self.reportFarEndProblem(nil)
            }
        }) { [halted, system] in
            await CaptureStart.blocking { () -> MicStart in
                guard !halted.isSet else { return .denied }
                do { try openTap(system); return .started }
                catch { return .failed(String(describing: error)) }
            }
        } ?? .timedOut
        guard !stopped else {
            if result == .started { Thread.detachNewThread { [system] in system.stop() } }
            return
        }
        if result == .started {
            systemRunning = true
        } else if !systemRunning {
            if result != .timedOut { system.seal() }
            FileHandle.standardError.write(Data("system audio: \(Self.describe(result))\n".utf8))
        }
    }

    private func startMicrophone(status: @escaping @Sendable () -> AVAuthorizationStatus,
                                 timeout: TimeInterval) async -> MicStart {
        let mic = self.mic
        let url = dir.appendingPathComponent("mic.caf")
        // The mic track follows the same call the tap does: the microphone
        // that app is listening to is the one being spoken into, and it is
        // not always the system default.
        let families = tapFamilies
        let result = await Self.startMicrophone(
            status: status(),
            requestAccess: { [halted] in
                guard !halted.isSet else { return false }
                return await SetupPermissions.requestMicrophone() == .granted
            },
            timeout: timeout,
            start: { [halted] in
                guard !halted.isSet else { throw CancellationError() }
                try mic.start(writingTo: url, callApps: families)
            },
            late: { [weak self, mic] error in
                guard error == nil else { return }
                Task { @MainActor in
                    guard let self, !self.stopped else { mic.stop(); return }
                    self.microphoneStartedLate()
                }
            })
        if stopped {
            // Stopped while the start was in flight: put the engine down again.
            if result == .started { mic.stop() }
        } else if result == .started {
            micState = .running
        } else if case .starting = micState {
            // A late start may already have been adopted; it wins.
            micState = .notRunning(result)
        }
        return result
    }

    /// Whether the microphone track is being written now (a late start counts).
    var microphoneRunning: Bool {
        if case .running = micState { return true }
        return false
    }

    /// A start that outlived the watchdog finally returned.
    private func microphoneStartedLate() {
        micState = .running
        FileHandle.standardError.write(Data("mic: started late, adopted\n".utf8))
        onMicrophoneAdopted?()
    }

    /// The microphone start, as pure control flow: preflight the grant, run
    /// `start` on a background thread, and give up waiting after `timeout`.
    /// A late success still needs adoption or teardown after Stop.
    nonisolated static func startMicrophone(
        status: @autoclosure @escaping @Sendable () -> AVAuthorizationStatus,
        requestAccess: @escaping @Sendable () async -> Bool,
        timeout: TimeInterval,
        start: @escaping @Sendable () throws -> Void,
        late: @escaping @Sendable (Error?) -> Void
    ) async -> MicStart {
        let prompting = OSAllocatedUnfairLock(initialState: false)
        return await CaptureStart.bounded(timeout: timeout, late: { (result: MicStart) in
            if result == .started { late(nil) }
        }) {
            switch await CaptureStart.blocking(status) {
            case .authorized: break
            case .notDetermined:
                prompting.withLock { $0 = true }
                guard await requestAccess() else { return .denied }
                prompting.withLock { $0 = false }
            default: return .denied
            }
            return await CaptureStart.blocking {
                do { try start(); return .started }
                catch { return .failed(String(describing: error)) }
            }
        } ?? (prompting.withLock { $0 } ? .denied : .timedOut)
    }

    /// Delete a session folder whose tracks hold nothing beyond their headers
    /// and that has no meta.json (MEETONTRACK-189 P3-7). True when removed.
    @discardableResult
    nonisolated static func removeIfNothingRecorded(_ dir: URL) -> Bool {
        let fm = FileManager.default
        guard !fm.fileExists(atPath: dir.appendingPathComponent("meta.json").path) else { return false }
        for name in ["mic.caf", "system.caf"] {
            let size = (try? fm.attributesOfItem(
                atPath: dir.appendingPathComponent(name).path))?[.size] as? Int64 ?? 0
            if size > headerOnlyBytes { return false }
        }
        return (try? fm.removeItem(at: dir)) != nil
    }

    /// A CAF with nothing in it: the header AVAudioFile writes before audio.
    nonisolated static let headerOnlyBytes: Int64 = 4096

    /// The transcriber must never be given a missing file or an empty CAF header.
    nonisolated static func recordedFiles(mic: Bool, system: Bool) -> [String: String] {
        var files: [String: String] = [:]
        if mic { files["mic"] = "mic.caf" }
        if system { files["system"] = "system.caf" }
        return files
    }

    /// Stop both tracks, write meta.json, and drop the in-progress manifest.
    @discardableResult
    func stop(reason: String = "manual", meetingID: String? = nil, countdownElapsed: TimeInterval = 0) -> Bool {
        callWindow.stop()
        stallWatchdog?.invalidate()
        stallWatchdog = nil
        watchdog?.invalidate()
        watchdog = nil
        stopped = true
        halted.set()
        // Callbacks capture this session; dropping them ends the cycle.
        onFarEndProblem = nil
        onMicrophoneAdopted = nil
        if pausedSince != nil { resume() }
        if microphoneRunning { mic.stop() } else { mic.seal() }
        if systemRunning && hasAudio {
            system.stop()
        } else {
            system.seal()
            if systemRunning { Thread.detachNewThread { [system] in system.stop() } }
            systemRunning = false
        }
        guard hasAudio else {
            if !Self.removeIfNothingRecorded(dir) {
                try? FileManager.default.removeItem(at: dir.appendingPathComponent(Self.manifestFile))
            }
            return false
        }

        let ended = Date()
        let iso = ISO8601DateFormatter()

        // The tracks don't start on the same buffer; record how far each
        // lags the earliest so transcript timestamps share one clock.
        let micStart = mic.firstBufferAt ?? startedAt
        let systemStart = system.firstBufferAt ?? startedAt
        let earliest = min(micStart, systemStart)

        let files = Self.recordedFiles(mic: mic.wroteAudio, system: system.wroteAudio)
        var meta: [String: Any] = [
            "started": iso.string(from: startedAt),
            "ended": iso.string(from: ended),
            "duration_seconds": Int(ended.timeIntervalSince(startedAt)),
            "files": files,
            "start_offset_ms": files.count == 2 ? [
                "mic": Int(micStart.timeIntervalSince(earliest) * 1000),
                "system": Int(systemStart.timeIntervalSince(earliest) * 1000),
            ] : files.mapValues { _ in 0 },
            "trigger": trigger.rawValue,
            "stop_reason": reason,
            "system_audio": {
                if systemRunning, case .apps(let families) = system.scope {
                    return "app: " + families.sorted().joined(separator: ", ")
                }
                return "all"
            }(),
        ]
        // Only a new, clean stop can bind the recording to its archive entry (MEETONTRACK-202).
        if let meetingID { meta["meeting_id"] = meetingID }
        if reason == "call-window-closed" { meta["countdown_elapsed_seconds"] = Int(countdownElapsed) }
        if let title { meta["title"] = title }
        meta.merge(context.metaFields) { current, _ in current }
        if pausedFor > 0 { meta["paused_seconds"] = Int(pausedFor) }
        if !trackEverStalled.isEmpty { meta["stalled_tracks"] = trackEverStalled.sorted() }
        let problems = currentCaptureProblems(now: ended)
        if !problems.isEmpty {
            meta["capture_problems"] = problems
            if let cause = farEndProblem(now: ended) { meta["far_end_cause"] = cause.rawValue }
        }
        switch micState {
        case .running: meta["mic_capture"] = mic.capture.meta
        case .starting: meta["mic_start"] = "still-starting"
        case .notRunning(let outcome): meta["mic_start"] = Self.describe(outcome)
        }
        if systemRunning, !system.recoveryEvents.isEmpty { meta["system_recoveries"] = system.recoveryEvents }
        // Every route change the mic track survived: headphones connecting,
        // AirPods leaving an ear, a call app taking the device. Each one is a
        // seam in the track, and a transcript that goes strange after one is
        // explained here rather than guessed at.
        let restarts: [MicRecorder.Restart]
        if case .running = micState { restarts = mic.restarts } else { restarts = [] }
        if !restarts.isEmpty {
            meta["mic_restarts"] = restarts.map { $0.meta(iso: iso) }
        }

        if system.wroteAudio, !callWindow.speakers.turns.isEmpty, context.oneToOneRemoteSpeaker == nil {
            do { try callWindow.save(to: dir, audioStart: mic.wroteAudio ? earliest : systemStart) }
            catch { appendSessionLog("Could not save call-window timing", to: dir) }
        }
        Self.write(meta: meta, to: dir)
        try? FileManager.default.removeItem(at: dir.appendingPathComponent(Self.manifestFile))
        return true
    }

    /// Attach/detach optional live-ASR consumers without touching the durable
    /// recording. Installing midway through a meeting deliberately receives
    /// only new buffers, so enabling live text never performs catch-up work.
    func installLiveAudioSinks(mic micSink: LiveAudioSink?, system systemSink: LiveAudioSink?) {
        mic.installLiveAudioSink(micSink)
        system.installLiveAudioSink(systemSink)
    }


    // MARK: - pause

    private(set) var isPaused = false

    /// Keep capturing but write silence to both tracks. Capture is deliberately
    /// not torn down: rebuilding the tap and the engine mid-session is the
    /// riskiest thing this program does, and a pause is exactly when you don't
    /// want to gamble on it coming back. Writing silence also keeps both files
    /// growing, which keeps the stall watchdog honest and keeps every timestamp
    /// after the pause aligned to the wall clock.
    func pause() {
        guard !isPaused else { return }
        isPaused = true
        updateCallWindow()
        pausedSince = Date()
        mic.setLiveAudioPaused(true)
        system.setLiveAudioPaused(true)
        mic.isMuted = true
        system.isMuted = true
    }

    func resume() {
        guard isPaused else { return }
        isPaused = false
        updateCallWindow()
        if let since = pausedSince { pausedFor += Date().timeIntervalSince(since) }
        pausedSince = nil
        mic.isMuted = false
        system.isMuted = false
        mic.setLiveAudioPaused(false)
        system.setLiveAudioPaused(false)
    }

    // MARK: - levels

    /// When either track last carried something audible. The auto-record
    /// controller's silence backstop reads this; nil means nothing has been
    /// heard on that track yet.
    var lastMicSoundAt: Date? { mic.lastSoundAt }
    var lastSystemSoundAt: Date? { system.lastSoundAt }

    /// False when either track's sample format defeated the level meter. The
    /// silence backstop must then stand down — "can't measure" and "silent"
    /// look identical, and only one of them should end a meeting.
    var levelsMeasurable: Bool { mic.levelMeasurable && system.levelMeasurable }

    /// Evidence that the far-end track's quiet may be our capture failing
    /// rather than the call being over. A stalled file is confirmed failure.
    /// Running output is weaker: it means open output I/O, not audible
    /// samples, and a browser keeps a silent stream open after a call.
    var callTrackStalled: Bool { trackStalled.contains("system") }
    private(set) var callAppHasOutput = false
    var pendingRecoveryAttempts: Int? { systemRunning ? system.pendingRecoveryAttempts : nil }

    /// When live recognition last turned microphone audio into words. Words,
    /// not level: room noise moves the level meter but is not you talking
    /// (MEETONTRACK-137, MEETONTRACK-207). nil while live recognition is off.
    private(set) var lastMicSpeechAt: Date?
    private var micSpeechMark: String?

    /// `mark` names the newest recognised microphone line; a new or grown
    /// line means you are speaking now.
    func noteLiveMicSpeech(_ mark: String?, now: Date = Date()) {
        guard let mark, mark != micSpeechMark else { return }
        micSpeechMark = mark
        lastMicSpeechAt = now
    }

    // MARK: - far end not recorded

    /// The far end has carried nothing audible all session (see
    /// `SystemAudioRecorder.farEndProblem`). Vetoes the no-call-audio stop.
    func farEndProblem(now: Date = Date()) -> SystemAudioRecorder.FarEndProblem? {
        systemRunning ? system.farEndProblem(sessionStartedAt: startedAt, now: now) : .neverHeard
    }

    /// Told when the far end turns out not to be recorded while you talk, and
    /// again (with nil) if it is heard after all.
    var onFarEndProblem: ((SystemAudioRecorder.FarEndProblem?) -> Void)?
    private var reportedFarEndProblem: SystemAudioRecorder.FarEndProblem?

    /// A session expected to have a far end: one we started for a call, or
    /// one a call app was holding the mic for. A voice memo has none.
    private var expectsFarEnd: Bool { trigger != .manual || !tapFamilies.isEmpty }

    /// What meta.json's `capture_problems` says, and whether the live warning
    /// is up: the far end was never heard in a call while you were heard.
    nonisolated static func captureProblems(
        expectsFarEnd: Bool, micHeard: Bool, farEnd: SystemAudioRecorder.FarEndProblem?,
        micRecorded: Bool = true, systemFailed: Bool = false
    ) -> [String] {
        // A missing microphone is said in the report too, not only in meta.
        (micRecorded ? [] : ["mic_not_recorded"])
            + (systemFailed || (expectsFarEnd && micHeard && farEnd != nil) ? ["far_end_not_recorded"] : [])
    }

    private func currentCaptureProblems(now: Date) -> [String] {
        Self.captureProblems(
            expectsFarEnd: expectsFarEnd, micHeard: mic.lastSoundAt != nil,
            farEnd: farEndProblem(now: now), micRecorded: mic.wroteAudio, systemFailed: !systemRunning)
    }

    // MARK: - discarding

    /// Delete the whole session folder. Used for automatic recordings that
    /// turned out to be too short to be a meeting — a mic that opened for a
    /// few seconds is a false positive, and keeping it means the recordings
    /// folder fills with rubbish nobody deletes.
    func discard() {
        try? FileManager.default.removeItem(at: dir)
    }

    // MARK: - what is being recorded right now

    /// Every session folder that still holds an in-progress manifest, with the
    /// pid that wrote it and the moment it started.
    ///
    /// This is the only answer on disk to "is something being recorded right
    /// now". `meta.json` is written when a recording stops, so anything that
    /// reads it — `meetingcopilot sessions`, the transcription queue — can only ever
    /// say no, which is the wrong answer in exactly the case that matters
    /// (.issues/005).
    nonisolated static func inProgress(root: URL) -> [RecordingInProgress] {
        let fm = FileManager.default
        guard let entries = try? fm.contentsOfDirectory(
            at: root, includingPropertiesForKeys: nil
        ) else { return [] }

        let iso = ISO8601DateFormatter()
        var found: [RecordingInProgress] = []

        for dir in entries.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            let manifestURL = dir.appendingPathComponent(manifestFile)
            guard fm.fileExists(atPath: manifestURL.path) else { continue }
            // A manifest beside a meta.json is litter from a stop that failed
            // to delete it, not a recording: that session has ended, and
            // recoverInterrupted tidies the file away on the next launch.
            guard !fm.fileExists(atPath: dir.appendingPathComponent("meta.json").path) else {
                continue
            }
            guard
                let data = try? Data(contentsOf: manifestURL),
                let manifest = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                let pid = manifest["pid"] as? Int32
            else { continue }

            // The same liveness test recovery uses.
            found.append(RecordingInProgress(
                dir: dir,
                pid: pid,
                started: (manifest["started"] as? String).flatMap { iso.date(from: $0) },
                ownerIsAlive: ProcessStart.ownerAlive(manifest)
            ))
        }
        return found
    }

    // MARK: - crash recovery

    /// Adopt sessions left behind by a crash: a folder with an in-progress
    /// manifest, no meta.json, and no live process owning it. Writes the
    /// meta.json the clean-stop path would have written, so the normal
    /// transcription queue picks the session up as if it had ended politely.
    ///
    /// Returns the recovered folders, oldest first.
    @discardableResult
    static func recoverInterrupted(root: URL) -> [URL] {
        guard let entries = try? FileManager.default.contentsOfDirectory(
            at: root, includingPropertiesForKeys: nil
        ) else { return [] }

        let fm = FileManager.default
        var recovered: [URL] = []

        for dir in entries.sorted(by: { $0.lastPathComponent < $1.lastPathComponent }) {
            let manifestURL = dir.appendingPathComponent(manifestFile)
            guard fm.fileExists(atPath: manifestURL.path) else { continue }
            guard !fm.fileExists(atPath: dir.appendingPathComponent("meta.json").path) else {
                // Clean stop that failed to delete its manifest — tidy up.
                try? fm.removeItem(at: manifestURL)
                continue
            }
            guard
                let data = try? Data(contentsOf: manifestURL),
                let manifest = try? JSONSerialization.jsonObject(with: data) as? [String: Any]
            else {
                FileHandle.standardError.write(Data(
                    "unreadable manifest in \(dir.lastPathComponent) — leaving it alone\n".utf8
                ))
                continue
            }

            // A live owner means a second meetingcopilot is recording into this folder
            // right now. Leave it strictly alone. The owner's start time
            // tells a recycled pid apart (MEETONTRACK-189).
            if ProcessStart.ownerAlive(manifest) { continue }

            // Something has to be in the tracks, or there's nothing to recover.
            // A track never written (a microphone that did not start) is left
            // out, so transcription reads the one that was (MEETONTRACK-189).
            let files = ((manifest["files"] as? [String: String]) ?? [:]).filter {
                fm.fileExists(atPath: dir.appendingPathComponent($0.value).path)
            }
            let sizes = files.values.compactMap { name -> Int64? in
                (try? fm.attributesOfItem(
                    atPath: dir.appendingPathComponent(name).path
                ))?[.size] as? Int64
            }
            guard let largest = sizes.max(), largest > 0 else {
                FileHandle.standardError.write(Data(
                    "interrupted session \(dir.lastPathComponent) has no audio — skipping\n".utf8
                ))
                // Nothing to recover, and a marker left here reads as a
                // recording forever and holds every later report back
                // (MEETONTRACK-189 P1-11). The empty folder goes with it.
                try? fm.removeItem(at: manifestURL)
                removeIfNothingRecorded(dir)
                continue
            }

            let iso = ISO8601DateFormatter()
            let started = (manifest["started"] as? String).flatMap { iso.date(from: $0) }
            // The last write to either track is when the recording really
            // ended — the process died without telling anyone.
            let ended = files.values.compactMap { name -> Date? in
                (try? fm.attributesOfItem(
                    atPath: dir.appendingPathComponent(name).path
                ))?[.modificationDate] as? Date
            }.max() ?? Date()

            var meta: [String: Any] = [
                "started": iso.string(from: started ?? ended),
                "ended": iso.string(from: ended),
                "duration_seconds": Int(ended.timeIntervalSince(started ?? ended)),
                "files": files,
                "start_offset_ms": manifest["start_offset_ms"] as? [String: Int] ?? [:],
                "trigger": manifest["trigger"] as? String ?? Trigger.manual.rawValue,
                "stop_reason": "recovered-after-crash",
                "recovered": true,
            ]
            if let title = manifest["title"] as? String { meta["title"] = title }
            if let app = manifest["app"] as? String { meta["app"] = app }
            if let calendar = manifest["calendar"] as? [String: Any] {
                meta["calendar"] = calendar
            }

            write(meta: meta, to: dir)
            try? fm.removeItem(at: manifestURL)
            recovered.append(dir)
        }

        if !recovered.isEmpty {
            FileHandle.standardError.write(Data(
                "recovered \(recovered.count) interrupted recording(s)\n".utf8
            ))
            notifyUser(
                title: localised(
                    "meetingcopilot — interrupted recording recovered",
                    "meetingcopilot — прерванная запись восстановлена"),
                body: recovered.map { $0.lastPathComponent }.joined(separator: ", ")
            )
        }
        return recovered
    }

    // MARK: -

    /// Record who owns this folder and what it is, so a crash is recoverable.
    /// Written once at start and refreshed when the tracks' first buffers have
    /// landed (the offsets aren't known before then).
    private func writeManifest() {
        let iso = ISO8601DateFormatter()
        var manifest: [String: Any] = [
            "pid": ProcessInfo.processInfo.processIdentifier,
            "started": iso.string(from: startedAt),
            "files": ["mic": "mic.caf", "system": "system.caf"],
            "trigger": trigger.rawValue,
        ]
        if let title { manifest["title"] = title }
        if let ownStart = ProcessStart.of(ProcessInfo.processInfo.processIdentifier) {
            manifest["pid_started"] = ownStart
        }
        manifest.merge(context.metaFields) { current, _ in current }
        if let micStart = mic.firstBufferAt, let systemStart = system.firstBufferAt {
            let earliest = min(micStart, systemStart)
            manifest["start_offset_ms"] = [
                "mic": Int(micStart.timeIntervalSince(earliest) * 1000),
                "system": Int(systemStart.timeIntervalSince(earliest) * 1000),
            ]
        }
        if let data = try? JSONSerialization.data(
            withJSONObject: manifest, options: [.prettyPrinted, .sortedKeys]
        ) {
            try? data.write(to: dir.appendingPathComponent(Self.manifestFile), options: .atomic)
        }
    }

    private static func write(meta: [String: Any], to dir: URL) {
        if let data = try? JSONSerialization.data(
            withJSONObject: meta,
            options: [.prettyPrinted, .sortedKeys]
        ) {
            try? data.write(to: dir.appendingPathComponent("meta.json"), options: .atomic)
        }
    }

    /// Compare each track file's size against the last poll. Growth clears any
    /// stall state (and announces recovery); a freeze past the threshold
    /// notifies once per stall episode, so a track that dies, recovers, and
    /// dies again alerts both times without spamming in between.
    private func checkTrackLiveness() {
        let now = Date()
        var offsetsPending = false

        for name in ["mic", "system"] {
            let path = dir.appendingPathComponent("\(name).caf").path
            guard let size = (try? FileManager.default
                .attributesOfItem(atPath: path))?[.size] as? Int64 else { continue }

            if size != trackSize[name] {
                trackSize[name] = size
                trackLastGrew[name] = now
                if trackStalled.remove(name) != nil {
                    notifyUser(
                        title: localised(
                            "meetingcopilot: \(name) track recovered",
                            "meetingcopilot: дорожка \(name) снова пишется"),
                        body: localised(
                            "\(name) audio is being written again.",
                            "Звук \(name) снова записывается."),
                        opening: dir
                    )
                }
            } else if let last = trackLastGrew[name], !trackStalled.contains(name),
                      now.timeIntervalSince(last) >= Self.stallThreshold {
                trackStalled.insert(name)
                trackEverStalled.insert(name)
                notifyUser(
                    title: localised(
                        "meetingcopilot: \(name) track stalled", "meetingcopilot: дорожка \(name) встала"),
                    body: localised(
                        "No \(name) audio written for \(Int(now.timeIntervalSince(last)))s",
                        "Звук \(name) не пишется уже \(Int(now.timeIntervalSince(last))) с")
                        + " — the recording may be incomplete.",
                    opening: dir
                )
            }
        }

        if systemRunning { followCallApp(now: now) }
        noticeFarEndProblem(now: now)

        // Which microphone is the right one is not settled once at the start.
        // The call app can move to another device without anything
        // system-wide changing, and a default that changes under a running
        // engine is silent in every other way, so the question is asked again
        // on every tick. Both are cheap; being on the wrong microphone for an
        // hour is not.
        if case .running = micState {
            mic.follow(callApps: tapFamilies)
        }

        // Refresh the manifest once both first buffers have landed, so a crash
        // recovers with the same clock alignment a clean stop would have had.
        if !manifestOffsetsWritten, mic.firstBufferAt != nil, system.firstBufferAt != nil {
            manifestOffsetsWritten = true
            offsetsPending = true
        }
        if offsetsPending { writeManifest() }
    }

    private var manifestOffsetsWritten = false

    func noticeFarEndProblem(now: Date) {
        // Only the far-end problem raises this warning; a missing microphone has its own.
        let problem = currentCaptureProblems(now: now).contains("far_end_not_recorded")
            ? farEndProblem(now: now) : nil
        reportFarEndProblem(problem)
    }

    private func reportFarEndProblem(_ problem: SystemAudioRecorder.FarEndProblem?) {
        guard problem != reportedFarEndProblem else { return }
        reportedFarEndProblem = problem
        // This warning replaces the later, vaguer one below.
        if problem != nil { farEndWarningShown = true }
        if problem == .silentTap { SetupState.forgetSystemAudioHeard() }
        onFarEndProblem?(problem)
    }

    /// Keep the tap pointed at the call as its processes come and go, and
    /// notice if that leaves us recording silence.
    private func followCallApp(now: Date) {
        let callHasOutput = AudioProcesses.matching(families: tapFamilies).contains { $0.runningOutput }
        callAppHasOutput = callHasOutput
        system.checkHealth(now: now, callHasOutput: callHasOutput)
        if case .apps = system.scope {
            let settings = Config.autoRecord()
            let mic = MicActivityMonitor.check(
                callApps: settings.callApps, ignoring: settings.ignoreApps
            )
            // A second call app joining the session counts too: clicking a Zoom
            // link during a browser call is an ordinary thing to do, and the
            // far-end track shouldn't go quiet because of it.
            let families = Array(Set(tapFamilies).union(mic.families)).sorted()
            if families != tapFamilies { tapFamilies = families }
            system.refresh(scope: .apps(tapFamilies))
        }

        // The failure mode of a scoped tap is silence with no error: a tap on
        // the wrong process delivers zeroed buffers for as long as you like.
        // If you have been talking and nothing has come back for five minutes,
        // say so — once — rather than letting an hour go by.
        guard !farEndWarningShown else { return }
        guard Self.shouldWarnAboutFarEndSilence(
            scope: system.scope,
            recordingStartedAt: startedAt,
            micLastSoundAt: mic.lastSoundAt,
            systemLastSoundAt: system.lastSoundAt,
            now: now
        ) else { return }
        let farEndSilentFor = now.timeIntervalSince(system.lastSoundAt ?? startedAt)
        farEndWarningShown = true
        // No config advice: the person reading this is not editing files.
        let detail = (
            "Nothing has been heard from the other side for \(Int(farEndSilentFor / 60)) min. Check the call's sound output and System Audio Recording permission.",
            "От собеседника ничего не слышно уже \(Int(farEndSilentFor / 60)) мин. Проверьте вывод звука звонка и разрешение на запись системного аудио."
        )
        notifyUser(
            title: localised(
                "meetingcopilot: nothing from the far end", "meetingcopilot: от дальней стороны ничего нет"),
            body: localised(detail.0, detail.1)
        )
    }

    nonisolated static func describe(_ outcome: MicStart) -> String {
        switch outcome {
        case .started: return "started"
        case .denied: return "denied"
        case .timedOut: return "timed-out"
        case .failed(let detail): return "failed: " + detail
        }
    }

    nonisolated static func shouldWarnAboutFarEndSilence(
        scope: SystemAudioRecorder.Scope,
        recordingStartedAt: Date,
        micLastSoundAt: Date?,
        systemLastSoundAt: Date?,
        now: Date
    ) -> Bool {
        _ = scope // Both app-scoped and global taps can silently lose permission.
        let youSpokeRecently = micLastSoundAt.map { now.timeIntervalSince($0) < 120 } ?? false
        let farEndSilentFor = now.timeIntervalSince(systemLastSoundAt ?? recordingStartedAt)
        return youSpokeRecently && farEndSilentFor > 300
    }
}

/// A one-way flag shared with a background thread.
final class HaltFlag: @unchecked Sendable {
    private let lock = NSLock()
    private var value = false
    var isSet: Bool { lock.lock(); defer { lock.unlock() }; return value }
    func set() { lock.lock(); value = true; lock.unlock() }
}

/// When a process started, so a marker's pid can be told apart from a later
/// process that was handed the same number.
enum ProcessStart {
    /// Epoch seconds, or nil when the process is gone or cannot be read.
    nonisolated static func of(_ pid: Int32) -> Double? {
        var info = kinfo_proc()
        var size = MemoryLayout<kinfo_proc>.stride
        var mib: [Int32] = [CTL_KERN, KERN_PROC, KERN_PROC_PID, pid]
        guard sysctl(&mib, 4, &info, &size, nil, 0) == 0, size > 0 else { return nil }
        let start = info.kp_proc.p_un.__p_starttime
        guard start.tv_sec > 0 else { return nil }
        return Double(start.tv_sec) + Double(start.tv_usec) / 1_000_000
    }

    /// The marker's writer is still running: its pid is alive and, when the
    /// marker recorded one, started at the recorded time. A marker without a
    /// start time (older builds) falls back to the pid alone.
    nonisolated static func ownerAlive(_ manifest: [String: Any]) -> Bool {
        guard let raw = (manifest["pid"] as? NSNumber)?.int64Value, raw > 1, raw < Int64(Int32.max),
              case let pid = Int32(raw),
              kill(pid, 0) == 0 else { return false }
        guard let recorded = (manifest["pid_started"] as? NSNumber)?.doubleValue,
              let actual = of(pid) else { return true }
        return abs(actual - recorded) < 1
    }
}
