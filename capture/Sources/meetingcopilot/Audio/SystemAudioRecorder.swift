@preconcurrency import AVFoundation
import CoreAudio
import Foundation
import os.lock

/// Records system audio output to a file via a Core Audio process tap
/// (macOS 14.2+). No virtual device, no kernel extension — the tap mixes the
/// chosen processes' output to stereo and hands us buffers through a private
/// aggregate device. First use triggers the one-time "System Audio Recording"
/// TCC prompt and lights the purple recording indicator while active.
// One worker owns setup until handoff. Only locked state and the live relay cross that boundary.
final class SystemAudioRecorder: @unchecked Sendable {
    /// Whose output lands on the far-end track.
    enum Scope: Equatable {
        /// Everything the Mac plays. Safe and indiscriminate: notification
        /// dings, music and the video you opened afterwards all count as "the
        /// meeting", both in the transcript and in the auto-record loop's
        /// judgement of whether anyone is still talking.
        case everything
        /// Only processes belonging to these bundle-id families — the call
        /// app. Cleaner recordings, and a far-end silence signal that means
        /// what it says.
        case apps([String])
    }

    enum RecorderError: Error, CustomStringConvertible {
        case tapCreationFailed(OSStatus)
        case tapFormatUnreadable(OSStatus)
        case aggregateCreationFailed(OSStatus)
        case ioProcCreationFailed(OSStatus)
        case deviceStartFailed(OSStatus)
        case fileCreationFailed(Error)

        var description: String {
            switch self {
            case .tapCreationFailed(let s):
                return "process tap creation failed (OSStatus \(s)) — check System Settings → Privacy & Security → Screen & System Audio Recording"
            case .tapFormatUnreadable(let s): return "couldn't read tap stream format (OSStatus \(s))"
            case .aggregateCreationFailed(let s): return "aggregate device creation failed (OSStatus \(s))"
            case .ioProcCreationFailed(let s): return "IO proc creation failed (OSStatus \(s))"
            case .deviceStartFailed(let s): return "device start failed (OSStatus \(s))"
            case .fileCreationFailed(let e): return "output file creation failed: \(e)"
            }
        }
    }

    private(set) var scope: Scope = .everything
    /// The audio objects currently in the tap. Compared on refresh so a tap is
    /// only rewritten when the app's set of processes has actually changed.
    private var tappedObjects: [AudioObjectID] = []
    private var refreshFailed = false

    private var tapID = AudioObjectID(kAudioObjectUnknown)
    private var aggregateID = AudioObjectID(kAudioObjectUnknown)
    private var procID: AudioDeviceIOProcID?
    /// Writing, conversion and level tracking run here, never on Core Audio's
    /// real-time thread: the IOProc only copies the buffer (MEETONTRACK-210).
    private let queue = DispatchQueue(label: "com.aiagentlabs.meeting-copilot.system-tap")
    /// The rate the aggregate device delivers at; a change means the clock
    /// device switched (a headset's mic turning on) and the tap is rebuilt.
    private var deliveredRate: Double?
    /// The call app's processes stayed silent through rebuilds while it
    /// played, so the tap now records the whole system for the rest of the
    /// session (MEETONTRACK-209); `refresh` no longer narrows it back.
    private(set) var widenedToEverything = false
    private let liveAudio = LiveAudioBufferRelay()
    private static let starting = NSLock()
    private(set) var isRecording = false
    private var outputDevice: AudioObjectID?
    private var lastRecoveryAt: Date?
    private var recoveryAttempts = 0
    private var stall = CaptureRecoveryPolicy.Stall()
    // Serialized with writes so the first resumed buffer can close the gap.
    private var events: [[String: String]] = []
    private var previousDelivery: Date?
    private var pendingGap = false
    var recoveryEvents: [[String: String]] { queue.sync { events } }
    private var converter: AVAudioConverter?

    // Thread-safe shared state: accessed from both the main thread and the
    // IOProc callback (background serial queue) without further sync.
    // Every access is serialized by OSAllocatedUnfairLock. AVAudioFile itself
    // is not Sendable, so the lock is the synchronization boundary.
    private struct LockedState: @unchecked Sendable {
        var file: AVAudioFile?
        var firstBufferAt: Date?
        var lastSoundAt: Date?
        var levelMeasurable = true
        var bufferCount = 0
        var highestPeak: Float = 0
        var lastBufferAt: Date?
        var lastAudibleAt: Date?
        var muted = false
        var sealed = false
        var wroteAudio = false
    }
    private let state = OSAllocatedUnfairLock(initialState: LockedState())

    /// Wall-clock time of the last buffer louder than the noise floor — the
    /// far end saying something. nil means nothing audible yet.
    var lastSoundAt: Date? { state.withLock { $0.lastSoundAt } }

    /// Read the watchdog's recovery signal without waiting on the file queue.
    var pendingRecoveryAttempts: Int? {
        guard let lastRecoveryAt,
              state.withLock({ ($0.lastAudibleAt ?? .distantPast) <= lastRecoveryAt }) else { return nil }
        return recoveryAttempts
    }

    /// False once a buffer arrived in a sample format we can't measure.
    var levelMeasurable: Bool { state.withLock { $0.levelMeasurable } }

    /// A process tap can start successfully yet return zeroes forever when its
    /// privacy grant is missing. File growth cannot distinguish that failure.
    func isDigitallySilent(now: Date = Date()) -> Bool {
        state.withLock { s in
            guard s.levelMeasurable else { return false }
            return Self.isDigitallySilent(
                firstBufferAt: s.firstBufferAt,
                bufferCount: s.bufferCount,
                highestPeak: s.highestPeak,
                now: now
            )
        }
    }

    static func isDigitallySilent(
        firstBufferAt: Date?,
        bufferCount: Int,
        highestPeak: Float,
        now: Date,
        grace: TimeInterval = 10
    ) -> Bool {
        guard let firstBufferAt, bufferCount > 0 else { return false }
        return now.timeIntervalSince(firstBufferAt) >= grace && highestPeak == 0
    }

    /// Why the far end is not being recorded, when it looks like our capture
    /// failing rather than a quiet call (MEETONTRACK-189 P0-1/P0-2/P1-10).
    enum FarEndProblem: String, Sendable {
        /// Nothing but exact zeros: the System Audio Recording grant is the
        /// usual cause.
        case silentTap = "system_audio_permission"
        /// Samples arrive, but none has ever reached the speech threshold.
        case neverHeard = "never_heard"
    }

    /// How long a session runs before "never heard" counts. A call often opens
    /// with a few seconds of nobody speaking; it rarely opens with this many.
    static let neverHeardAfter: TimeInterval = 45

    /// The one "far end not recorded" signal. Its consumers: the no-call-audio
    /// veto, the live capture warning with its banner, and `capture_problems`
    /// in meta.json.
    func farEndProblem(sessionStartedAt: Date, now: Date = Date()) -> FarEndProblem? {
        state.withLock { s in
            Self.farEndProblem(
                sessionStartedAt: sessionStartedAt, firstBufferAt: s.firstBufferAt,
                bufferCount: s.bufferCount, highestPeak: s.highestPeak,
                lastSoundAt: s.lastSoundAt, levelMeasurable: s.levelMeasurable, now: now)
        }
    }

    static func farEndProblem(
        sessionStartedAt: Date,
        firstBufferAt: Date?,
        bufferCount: Int,
        highestPeak: Float,
        lastSoundAt: Date?,
        levelMeasurable: Bool,
        now: Date
    ) -> FarEndProblem? {
        // "Can't measure" is not "silent".
        guard levelMeasurable, lastSoundAt == nil,
              now.timeIntervalSince(sessionStartedAt) >= neverHeardAfter else { return nil }
        return isDigitallySilent(
            firstBufferAt: firstBufferAt, bufferCount: bufferCount,
            highestPeak: highestPeak, now: now) ? .silentTap : .neverHeard
    }

    /// While muted the tap keeps running and silence is written instead of the
    /// audio, so the track stays wall-clock aligned across a pause.
    var isMuted: Bool {
        get { state.withLock { $0.muted } }
        set { state.withLock { $0.muted = newValue } }
    }

    var isSealed: Bool { state.withLock { $0.sealed } }
    var wroteAudio: Bool { state.withLock { $0.wroteAudio } }

    /// Stop can race start. Only the worker may tear down a half-built tap.
    func seal() {
        state.withLock {
            $0.sealed = true
            $0.file = nil
        }
    }

    private var file: AVAudioFile? {
        get { state.withLock { $0.file } }
        set { state.withLock { if !$0.sealed { $0.file = newValue } } }
    }

    /// Wall-clock time of the first captured buffer — the track's true start,
    /// used to offset-align the two tracks' transcript timestamps.
    var firstBufferAt: Date? { state.withLock { $0.firstBufferAt } }

    /// Start capturing system audio as PCM in `url` (use a .caf extension —
    /// CAF needs no finalization pass, so a crash mid-meeting loses nothing
    /// already written).
    func start(writingTo url: URL, scope: Scope = .everything) throws {
        // A timed-out driver can still be inside the system call. Never open a second one over it.
        guard Self.starting.try() else { throw CancellationError() }
        defer { Self.starting.unlock() }
        guard !isRecording else { return }

        let (description, objects) = Self.describe(scope)
        self.scope = objects.isEmpty ? .everything : scope
        tappedObjects = objects

        guard !isSealed else { throw CancellationError() }
        var newTapID = AudioObjectID(kAudioObjectUnknown)
        let status = AudioHardwareCreateProcessTap(description, &newTapID)
        guard status == noErr else { throw RecorderError.tapCreationFailed(status) }
        tapID = newTapID

        do {
            guard !isSealed else { throw CancellationError() }
            try createAggregateDevice(tapUUID: description.uuid)
            let format = try tapStreamFormat()
            guard !isSealed else { throw CancellationError() }
            file = try makeFile(url: url, format: format)
            guard file != nil else { throw CancellationError() }
            try installIOProc(format: format)
        } catch {
            cleanup()
            throw error
        }

        stall.startedAt = Date()
        isRecording = true
        outputDevice = AudioDevices.defaultOutput()
    }

    /// The tap keeps delivering during mute. Only missing callbacks matter here.
    func checkStall(now: Date = Date()) {
        guard isRecording, stall.isDue(now: now, lastBufferAt: state.withLock({ $0.lastBufferAt })),
              let outputFile = file else { return }
        rebuild(outputFile, now: now, currentOutput: AudioDevices.defaultOutput(), widened: false)
    }

    /// Keep route and silence recovery on the slow watchdog. A stopped tap
    /// belongs to checkStall, including while waiting for its first buffer.
    func checkHealth(now: Date = Date(), callHasOutput: Bool) {
        guard isRecording, let outputFile = file else { return }
        let signal = state.withLock { ($0.lastBufferAt, $0.lastAudibleAt, $0.muted) }
        guard !signal.2, let last = signal.0, !stall.isDue(now: now, lastBufferAt: last) else { return }
        if let recovered = lastRecoveryAt, let audible = signal.1, audible > recovered {
            recoveryAttempts = 0
        }
        let currentOutput = AudioDevices.defaultOutput()
        let rateChanged = deliveredRate != nil && AudioDevices.nominalRate(of: aggregateID) != deliveredRate
        let routeChanged = currentOutput != outputDevice || rateChanged
        guard CaptureRecoveryPolicy.shouldRecover(
            now: now, firstBufferAt: firstBufferAt,
            lastAudibleAt: signal.1, outputChanged: routeChanged,
            callHasOutput: callHasOutput, lastRecoveryAt: lastRecoveryAt,
            attempts: recoveryAttempts
        ) else { return }
        var widened = false
        if case .apps = scope, !routeChanged, SystemTapPolicy.shouldWidenToEverything(
            scopeIsApps: true, attempts: recoveryAttempts, callHasOutput: callHasOutput
        ) {
            scope = .everything
            widenedToEverything = true
            widened = true
        }
        recoveryAttempts += 1
        rebuild(outputFile, now: now, currentOutput: currentOutput, widened: widened)
    }

    private func rebuild(_ outputFile: AVAudioFile, now: Date, currentOutput: AudioObjectID?, widened: Bool) {
        outputDevice = currentOutput
        if let procID { AudioDeviceStop(aggregateID, procID) }
        cleanup(preserveFile: true)
        // The IOProc has stopped and cleanup drained all old writes.
        lastRecoveryAt = Date()
        let hadBuffers = state.withLock { s in
            defer { s.lastBufferAt = nil }
            return s.lastBufferAt != nil
        }
        defer { stall.rebuilt(at: Date(), hadBuffers: hadBuffers) }
        queue.sync {
            // Count one continuous gap only once, on the attempt that closes it.
            events.append(["at": ISO8601DateFormatter().string(from: now),
                           "status": widened ? "widened_to_all" : "restarted",
                           "gap_seconds": "0"])
            pendingGap = true
        }
        do {
            let (description, objects) = Self.describe(scope)
            var newTap = AudioObjectID(kAudioObjectUnknown)
            let status = AudioHardwareCreateProcessTap(description, &newTap)
            guard status == noErr else { throw RecorderError.tapCreationFailed(status) }
            tapID = newTap
            tappedObjects = objects
            try createAggregateDevice(tapUUID: description.uuid)
            let format = try tapStreamFormat()
            let newConverter = format == outputFile.processingFormat ? nil
                : AVAudioConverter(from: format, to: outputFile.processingFormat)
            if format != outputFile.processingFormat && newConverter == nil {
                throw RecorderError.tapFormatUnreadable(-1)
            }
            // The converter is used on the work queue; swap it there, after the
            // old tap's last buffer was written.
            queue.sync { converter = newConverter }
            try installIOProc(format: format)
            FileHandle.standardError.write(Data((widened
                ? "system tap: the call app stayed silent through rebuilds — recording all system audio now\n"
                : "system tap rebuilt after capture/route loss\n").utf8))
        } catch {
            cleanup(preserveFile: true)
            queue.sync {
                let index = events.count - 1
                events[index]["status"] = "failed"
                events[index]["error"] = String(describing: error)
            }
            FileHandle.standardError.write(Data("system tap recovery failed: \(error)\n".utf8))
        }
    }

    /// Stop capturing and finalize the file. Idempotent.
    func stop() {
        guard isRecording else { return }
        isRecording = false
        if let procID, aggregateID != kAudioObjectUnknown {
            AudioDeviceStop(aggregateID, procID)
        }
        cleanup(endingAt: Date())
        liveAudio.install(nil)
    }

    func installLiveAudioSink(_ sink: LiveAudioBufferRelay.Sink?) {
        liveAudio.install(sink)
    }

    func setLiveAudioPaused(_ paused: Bool) {
        liveAudio.isPaused = paused
    }

    /// Re-point the tap at the app's processes as they come and go — a
    /// browser renderer restarted by a reloaded tab, a helper the call app
    /// spawns when someone shares their screen, or a second call app joining
    /// the session. Cheap enough for the 15-second liveness tick.
    ///
    /// The tap's description is settable, so this never touches the aggregate
    /// device or the file — nothing about the recording is interrupted. If the
    /// system refuses, the existing tap keeps running and we say so once
    /// rather than every fifteen seconds for an hour.
    func refresh(scope newScope: Scope) {
        guard isRecording, tapID != kAudioObjectUnknown, !widenedToEverything else { return }
        guard case .apps = newScope else { return }

        let (description, objects) = Self.describe(newScope)
        guard !objects.isEmpty, objects != tappedObjects else { return }

        var address = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyDescription,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var value = description
        let status = withUnsafeMutablePointer(to: &value) { pointer in
            AudioObjectSetPropertyData(
                tapID, &address, 0, nil, UInt32(MemoryLayout<CATapDescription>.size), pointer
            )
        }
        guard status == noErr else {
            if !refreshFailed {
                refreshFailed = true
                FileHandle.standardError.write(Data(
                    ("system tap: can't update the tapped processes (OSStatus \(status)) — "
                        + "keeping the ones it started with\n").utf8
                ))
            }
            return
        }
        tappedObjects = objects
        scope = newScope
        FileHandle.standardError.write(Data(
            "system tap: now following \(objects.count) process(es)\n".utf8
        ))
    }

    // MARK: -

    /// Build a tap description for a scope, plus the audio objects it covers.
    /// An app scope that matches no running process comes back as a global tap
    /// — recording everything is wrong in a small way, recording nothing is
    /// wrong in the way that loses the meeting.
    private static func describe(_ scope: Scope) -> (CATapDescription, [AudioObjectID]) {
        var objects: [AudioObjectID] = []
        var bundleIDs: [String] = []
        if case .apps(let families) = scope {
            let processes = AudioProcesses.matching(families: families)
            objects = processes.map(\.object)
            bundleIDs = Array(Set(processes.map(\.bundleID))).sorted()
            if objects.isEmpty {
                FileHandle.standardError.write(Data(
                    ("system tap: nothing running for \(families.joined(separator: ", ")) — "
                        + "recording all system audio instead\n").utf8
                ))
            }
        }

        let description = objects.isEmpty
            ? CATapDescription(stereoGlobalTapButExcludeProcesses: [])
            : CATapDescription(stereoMixdownOfProcesses: objects)
        description.name = "meetingcopilot system tap"
        description.isPrivate = true
        description.muteBehavior = .unmuted

        if !objects.isEmpty, #available(macOS 26.0, *) {
            // Ask the system to keep following these apps across restarts: a
            // call app that relaunches mid-meeting otherwise drops out of the
            // tap silently, and a silent far-end track is the failure this
            // program exists to avoid.
            description.bundleIDs = bundleIDs
            description.isProcessRestoreEnabled = true
        }
        return (description, objects)
    }

    private func tapStreamFormat() throws -> AVAudioFormat {
        var address = AudioObjectPropertyAddress(
            mSelector: kAudioTapPropertyFormat,
            mScope: kAudioObjectPropertyScopeGlobal,
            mElement: kAudioObjectPropertyElementMain
        )
        var asbd = AudioStreamBasicDescription()
        var size = UInt32(MemoryLayout<AudioStreamBasicDescription>.size)
        let status = AudioObjectGetPropertyData(tapID, &address, 0, nil, &size, &asbd)
        guard status == noErr else { throw RecorderError.tapFormatUnreadable(status) }
        let deviceRate = AudioDevices.nominalRate(of: aggregateID)
        if let deviceRate, deviceRate != asbd.mSampleRate {
            FileHandle.standardError.write(Data(
                "system tap: the tap says \(Int(asbd.mSampleRate)) Hz, the device runs at \(Int(deviceRate)) Hz\n".utf8))
        }
        asbd.mSampleRate = SystemTapPolicy.deliveredRate(tapRate: asbd.mSampleRate, deviceRate: deviceRate)
        guard let format = AVAudioFormat(streamDescription: &asbd) else {
            throw RecorderError.tapFormatUnreadable(status)
        }
        deliveredRate = deviceRate
        return format
    }

    private func createAggregateDevice(tapUUID: UUID) throws {
        var desc: [String: Any] = [
            kAudioAggregateDeviceNameKey: "meetingcopilot-tap",
            kAudioAggregateDeviceUIDKey: UUID().uuidString,
            kAudioAggregateDeviceIsPrivateKey: true,
            kAudioAggregateDeviceIsStackedKey: false,
            kAudioAggregateDeviceTapAutoStartKey: true,
            kAudioAggregateDeviceSubDeviceListKey: [] as [[String: Any]],
            kAudioAggregateDeviceTapListKey: [
                [
                    kAudioSubTapUIDKey: tapUUID.uuidString,
                    kAudioSubTapDriftCompensationKey: true,
                ]
            ],
        ]
        // MEETONTRACK-89/209: a device holding only the tap has no clock of its
        // own and, with tap auto-start, runs only while something plays — the
        // far end fading to silence mid-call and rebuilds every pause. Clocked
        // by the speakers it runs for the whole call. "tap" keeps the old setup.
        if Config.systemAudioClock() == "output",
           let output = AudioDevices.defaultOutput(), let uid = AudioDevices.uid(of: output) {
            desc[kAudioAggregateDeviceMainSubDeviceKey] = uid
            desc[kAudioAggregateDeviceSubDeviceListKey] = [[kAudioSubDeviceUIDKey: uid]]
            desc[kAudioAggregateDeviceTapAutoStartKey] = false
        }
        var newAggregateID = AudioObjectID(kAudioObjectUnknown)
        let status = AudioHardwareCreateAggregateDevice(desc as CFDictionary, &newAggregateID)
        guard status == noErr else { throw RecorderError.aggregateCreationFailed(status) }
        aggregateID = newAggregateID
        stall.outputClock = desc[kAudioAggregateDeviceMainSubDeviceKey] != nil
    }

    private func makeFile(url: URL, format: AVAudioFormat) throws -> AVAudioFile {
        do {
            return try AVAudioFile(
                forWriting: url,
                settings: AudioFormats.pcmSettings(
                    sampleRate: format.sampleRate, channels: format.channelCount
                ),
                commonFormat: format.commonFormat,
                interleaved: format.isInterleaved
            )
        } catch {
            throw RecorderError.fileCreationFailed(error)
        }
    }

    private func installIOProc(format: AVAudioFormat) throws {
        let queue = self.queue
        let state = self.state
        // nil queue: called on Core Audio's I/O thread, which must never wait
        // on a file write (MEETONTRACK-210). It copies the tap's stream out of
        // the borrowed memory and hands the copy to the work queue. Pause is
        // read here, at capture time: a write queue that falls behind must not
        // let sound captured while paused through after a resume.
        var status = AudioDeviceCreateIOProcIDWithBlock(&procID, aggregateID, nil) {
            [weak self] _, inInputData, _, _, _ in
            guard let buffer = Self.copyTapStream(inInputData, format: format) else { return }
            let delivered = Date()
            let muted = state.withLock { s in
                s.lastBufferAt = delivered
                return s.muted
            }
            queue.async {
                guard let self, let file = self.file else { return }
                self.writeTracked(buffer, delivered: delivered, muted: muted, to: file)
            }
        }
        guard status == noErr, let procID else { throw RecorderError.ioProcCreationFailed(status) }

        status = AudioDeviceStart(aggregateID, procID)
        guard status == noErr else { throw RecorderError.deviceStartFailed(status) }
    }

    // Include sleep and startup even if delivery resumes before a tick. Check
    // file length only across discontinuities so jitter cannot accumulate pads.
    private func padGap(until end: Date, carried: TimeInterval = 0, to file: AVAudioFile) {
        let gap = end.timeIntervalSince(previousDelivery ?? end) - carried
        if pendingGap {
            pendingGap = false
            events[events.count - 1]["gap_seconds"] = String(max(0, gap))
        }
        guard gap > 0.05, let start = firstBufferAt else { return }
        let rate = file.processingFormat.sampleRate
        let missing = end.timeIntervalSince(start) - Double(file.length) / rate
        let frames = MicRecorder.silenceFrames(gap: missing, sampleRate: rate)
        do {
            try MicRecorder.writeSilence(frames: frames, to: file)
        } catch {
            FileHandle.standardError.write(Data("system gap write failed: \(error)\n".utf8))
        }
    }

    /// Write one tapped buffer, tracking its level on the way through and
    /// substituting silence while paused.
    private func writeTracked(_ buffer: AVAudioPCMBuffer, delivered: Date, muted: Bool, to file: AVAudioFile) {
        let peak = AudioLevel.peak(of: buffer)
        state.withLock { s in
            s.bufferCount += 1
            if s.firstBufferAt == nil { s.firstBufferAt = delivered }
            if let peak {
                if peak >= AudioLevel.audibleFloor { s.lastAudibleAt = delivered }
                s.highestPeak = max(s.highestPeak, peak)
                if peak >= AudioLevel.speechThreshold { s.lastSoundAt = delivered }
            } else {
                s.levelMeasurable = false
            }
        }

        let carried = Double(buffer.frameLength) / buffer.format.sampleRate
        padGap(until: delivered, carried: carried, to: file)
        previousDelivery = delivered

        var outgoing = buffer
        if muted {
            // The tap's buffer is Core Audio's memory, borrowed no-copy — the
            // silence has to be written into a buffer of our own.
            guard let silent = AudioLevel.silence(like: buffer) else { return }
            outgoing = silent
        }
        do {
            if let converter {
                let capacity = AVAudioFrameCount(ceil(Double(outgoing.frameLength) * file.processingFormat.sampleRate / outgoing.format.sampleRate)) + 32
                guard let converted = AVAudioPCMBuffer(pcmFormat: file.processingFormat, frameCapacity: capacity) else { return }
                let input = ConversionInput(buffer: outgoing)
                var error: NSError?
                converter.convert(to: converted, error: &error) { _, status in
                    guard input.take() else { status.pointee = .noDataNow; return nil }
                    status.pointee = .haveData
                    return input.buffer
                }
                if let error { throw error }
                guard converted.frameLength > 0 else { return }
                try file.write(from: converted)
            } else {
                try file.write(from: outgoing)
            }
            state.withLock { $0.wroteAudio = true }
            liveAudio.forward(outgoing)
        } catch {
            FileHandle.standardError.write(Data("system track write failed: \(error)\n".utf8))
        }
    }

    /// The tap's stream copied out of the aggregate's input: the last stream
    /// with the tap's channel count (`SystemTapPolicy.tapBuffers`).
    private static func copyTapStream(
        _ input: UnsafePointer<AudioBufferList>, format: AVAudioFormat
    ) -> AVAudioPCMBuffer? {
        let list = UnsafeMutableAudioBufferListPointer(UnsafeMutablePointer(mutating: input))
        guard let range = SystemTapPolicy.tapBuffers(
            channelsPerBuffer: list.map(\.mNumberChannels),
            tapChannels: format.channelCount, interleaved: format.isInterleaved
        ) else { return nil }
        let bytesPerFrame = Int(format.streamDescription.pointee.mBytesPerFrame)
        guard bytesPerFrame > 0 else { return nil }
        let frames = Int(list[range.lowerBound].mDataByteSize) / bytesPerFrame
        guard frames > 0,
              let copy = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: AVAudioFrameCount(frames))
        else { return nil }
        copy.frameLength = AVAudioFrameCount(frames)
        let target = UnsafeMutableAudioBufferListPointer(copy.mutableAudioBufferList)
        for (offset, index) in range.enumerated() where offset < target.count {
            guard let from = list[index].mData, let to = target[offset].mData else { return nil }
            let bytes = min(Int(list[index].mDataByteSize), Int(target[offset].mDataByteSize))
            memcpy(to, from, bytes)
        }
        return copy
    }

    private func cleanup(preserveFile: Bool = false, endingAt: Date? = nil) {
        if let procID, aggregateID != kAudioObjectUnknown {
            AudioDeviceDestroyIOProcID(aggregateID, procID)
        }
        procID = nil
        if aggregateID != kAudioObjectUnknown {
            AudioHardwareDestroyAggregateDevice(aggregateID)
            aggregateID = AudioObjectID(kAudioObjectUnknown)
        }
        if tapID != kAudioObjectUnknown {
            AudioHardwareDestroyProcessTap(tapID)
            tapID = AudioObjectID(kAudioObjectUnknown)
        }
        deliveredRate = nil
        // The work queue may still hold buffers of this tap: let them land
        // before the converter or file they use goes away.
        queue.sync {
            if let endingAt, let file { padGap(until: endingAt, to: file) }
            if !preserveFile { converter = nil; file = nil }
        }
    }

    private final class ConversionInput: @unchecked Sendable {
        let buffer: AVAudioPCMBuffer
        private let supplied = OSAllocatedUnfairLock(initialState: false)
        init(buffer: AVAudioPCMBuffer) { self.buffer = buffer }
        func take() -> Bool {
            supplied.withLock { used in
                guard !used else { return false }
                used = true
                return true
            }
        }
    }
}
