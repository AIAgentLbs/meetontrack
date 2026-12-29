@preconcurrency import AVFoundation
import FluidAudio
import Foundation
import os.lock

/// Runs the optional low-latency transcript beside the durable recorder, with
/// the same model the person chose for the final transcript (`stt.choice`).
/// The two speakers get independent recognizers sharing the heavyweight
/// CoreML model bundle. A choice that cannot run live (a cloud engine, a model
/// not downloaded, no choice yet) is a status with its reason; the recording
/// never depends on it.
actor LiveTranscriptionCoordinator {
    struct AudioPacket: @unchecked Sendable {
        let buffer: AVAudioPCMBuffer
        let end: TimeInterval
    }

    /// One FIFO per side. Keep the usual 48-buffer limit except while the
    /// consumer is finishing. A stalled finish is bounded by the watchdog.
    struct AudioInput: Sendable {
        private struct Pending: Sendable {
            var packets: [AudioPacket] = []
            var finishing = false
        }

        let ready = AsyncStream<Void>.makeStream(bufferingPolicy: .bufferingNewest(1))
        private let pending = OSAllocatedUnfairLock(initialState: Pending())

        /// False only for normal queue pressure. Recovery owns stalled decodes.
        func enqueue(_ packet: AudioPacket) -> Bool {
            pending.withLock { state in
                let overloaded = !state.finishing && state.packets.count >= 48
                if overloaded { state.packets.removeFirst() }
                if state.finishing, let first = state.packets.first,
                   packet.end - first.end >= RecognitionRecoveryPolicy.stallAfter {
                    return true
                }
                state.packets.append(packet)
                if state.packets.count == 1 { ready.continuation.yield(()) }
                return !overloaded
            }
        }

        func beginFinish() {
            pending.withLock { $0.finishing = true }
        }

        func drain() -> [AudioPacket] {
            pending.withLock { state in
                defer { state = Pending() }
                return state.packets
            }
        }
    }

    /// MEETONTRACK-251. Time a windowed utterance from captured audio, even
    /// when its first decoded word arrives only at finish.
    private struct Speech {
        static let pause = 1.2
        var start: Int?
        var end: Int?
        var quiet = 0.0
        var voiced = 0.0
        var sinceFinish = 2.0

        mutating func observe(peak: Float?, seconds: Double, at time: TimeInterval) {
            sinceFinish += seconds
            guard let peak else {
                quiet = 0
                return
            }
            if peak >= AudioLevel.speechThreshold {
                if start == nil { start = max(0, Int(((time - seconds) * 1000).rounded())) }
                end = Int((time * 1000).rounded())
                voiced += seconds
                quiet = 0
            } else if start != nil {
                quiet += seconds
                // Discard isolated clicks so they cannot date the next reply.
                if quiet >= Self.pause && (voiced * 1000).rounded() < 100 {
                    self = Speech(sinceFinish: sinceFinish)
                }
            }
        }

        // At most one padded finish per two seconds of audio on each side.
        var paused: Bool { quiet >= Self.pause && sinceFinish >= 2 }
    }

    typealias Status = LiveRecognitionStatus

    struct Snapshot: Sendable {
        let isRecording: Bool
        let isEnabled: Bool
        let entries: [LiveTranscriptState.Entry]
        let status: Status
        var captureWarnings: [CaptureWarning] = []
        var recognitionProgressAt: Date? = nil
        var recoveryAttempts: Int = 0

        /// Identity of the newest microphone line, text included, so a line
        /// that grows counts as speech too.
        var lastMicSpeechMark: String? {
            for case .speech(let block) in entries.reversed() where block.speaker == .you {
                return "\(block.startMilliseconds)|\(block.text)"
            }
            return nil
        }
    }

    struct CaptureWarning: Sendable, Encodable {
        let started_at: String
        var ended_at: String? = nil
        var reason = "system-audio-lost"
        /// Why, when it is known: "system_audio_permission" for a far-end tap
        /// that has delivered nothing but exact zeros.
        var cause: String? = nil
    }

    /// A capture problem the recorder found itself, raised whether or not live
    /// recognition is running. One open warning per reason.
    func noteCaptureWarning(reason: String, cause: String? = nil, since: Date = Date()) {
        guard isRecording,
              !captureWarnings.contains(where: { $0.reason == reason && $0.ended_at == nil })
        else { return }
        captureWarnings.append(CaptureWarning(
            started_at: ISO8601DateFormatter().string(from: since), reason: reason, cause: cause))
        publish()
    }

    func endCaptureWarning(reason: String) {
        guard let index = captureWarnings.lastIndex(where: { $0.reason == reason && $0.ended_at == nil })
        else { return }
        captureWarnings[index].ended_at = ISO8601DateFormatter().string(from: Date())
        publish()
    }

    struct SessionSinks: Sendable {
        let mic: LiveAudioBufferRelay.Sink
        let system: LiveAudioBufferRelay.Sink
    }

    private enum Source: Sendable, Hashable {
        case mic
        case system

        var speaker: LiveTranscriptState.Speaker {
            self == .mic ? .you : .them
        }
    }

    private let resolve: @Sendable () -> STTResolution
    private let liveReason: @Sendable (STTChoice) -> String?
    /// The choice the running (or failed) pipeline was started with; nil while unavailable.
    private var pipelineChoice: STTChoice?
    private var transcript = LiveTranscriptState()
    private var status: Status = .idle
    private var isRecording = false
    /// The capture itself is paused (Stop's undo window, or Pause): published as
    /// `paused` whatever recognition reports, so the server's watchdog sees it.
    private var capturePaused = false
    private var startedAt = Date()
    private var update: (@Sendable (Snapshot) -> Void)?
    /// Handing the recorders their sinks is deferred until the model is
    /// actually consuming audio — see `startPipeline`.
    private var attach: (@Sendable (SessionSinks?) -> Void)?
    private var drops: [Date] = []
    private var lastConsumedAt: [Source: Date] = [:]
    private var speech: [Source: Speech] = [:]
    private var micQuietSeconds: Double?
    /// The engine reports one running transcript per speaker and never says
    /// where an utterance ended, so the pause is what ends it here.
    private var partials = CumulativePartials()
    private var silentSeconds: [Source: Double] = [:]
    /// Set by the engine's callback the moment it decodes something, and read
    /// by the consumer that fed it. Both run outside this actor, and a hop
    /// through it would arrive after the audio it belongs to had been counted.
    private var decodedSomething: [Source: OSAllocatedUnfairLock<Bool>] = [:]
    private var callbackGeneration: [Source: Int] = [:]

    private var loadTask: Task<Void, Never>?
    private var consumerTasks: [Task<Void, Never>] = []
    private var inputs: [Source: AudioInput] = [:]
    private var managers: [Source: LiveRecognizer] = [:]
    private var sharedModels: (choice: STTChoice, models: LiveModels)?
    private var currentRemoteVoice: Int?
    private var lastSystemSignal: Date?
    private var captureWarnings: [CaptureWarning] = []
    private var healthTask: Task<Void, Never>?
    private var pipelineStartedAt = Date()
    private var recoveryPolicy = RecognitionRecoveryPolicy()
    private var recoveryExhausted = false
    private let inputTimes = OSAllocatedUnfairLock(initialState: [Source: Date]())

    init(
        resolve: @escaping @Sendable () -> STTResolution = { Config.speechRecognition() },
        liveReason: @escaping @Sendable (STTChoice) -> String? = { LiveModels.unavailableReason($0) }
    ) {
        self.resolve = resolve
        self.liveReason = liveReason
    }

    var snapshot: Snapshot {
        Snapshot(
            isRecording: isRecording,
            isEnabled: transcript.isEnabled,
            entries: transcript.entries,
            status: capturePaused ? .paused : status,
            captureWarnings: captureWarnings,
            recognitionProgressAt: lastConsumedAt.values.max(),
            recoveryAttempts: recoveryPolicy.attempts.count
        )
    }

    func beginRecording(
        enabled: Bool,
        update: @escaping @Sendable (Snapshot) -> Void,
        attach: @escaping @Sendable (SessionSinks?) -> Void
    ) {
        stopPipeline(releaseSharedModels: true)
        self.update = update
        self.attach = attach
        startedAt = Date()
        lastSystemSignal = nil
        captureWarnings = []
        isRecording = true
        capturePaused = false
        recoveryPolicy = RecognitionRecoveryPolicy()
        recoveryExhausted = false
        lastConsumedAt.removeAll()
        status = enabled ? .loading : .paused
        let epoch = transcript.beginRecording(enabled: enabled)
        publish()
        guard enabled else { return }
        startHealthWatchdog()
        startPipeline(epoch: epoch)
    }

    /// The caller detaches the old sinks before calling this, so no audio can
    /// enter a closing epoch; new sinks arrive through `attach` once the model
    /// is loaded and consuming.
    func setEnabled(_ enabled: Bool) {
        guard isRecording else { return }
        healthTask?.cancel()
        healthTask = nil
        recoveryPolicy = RecognitionRecoveryPolicy()
        recoveryExhausted = false
        stopPipeline(releaseSharedModels: enabled)
        if enabled { transcript.setEnabled(false) }
        let epoch = transcript.setEnabled(enabled)
        status = enabled ? .loading : .paused
        publish()
        guard enabled else { return }
        startHealthWatchdog()
        startPipeline(epoch: epoch)
    }

    func setCapturePaused(_ paused: Bool) {
        guard capturePaused != paused else { return }
        capturePaused = paused
        publish()
    }

    func finishRecording() async {
        transcript.finishRecording()
        isRecording = false
        capturePaused = false
        healthTask?.cancel()
        healthTask = nil
        status = .idle
        publish()
        // AppController's closures capture the recording session, while this
        // actor lives for the whole app. Keeping them here keeps its mic engine
        // and an explicitly enabled voice-processing route alive after Stop.
        update = nil
        attach = nil

        // In contrast to a temporary toggle, meeting stop is a hard memory
        // boundary: wait for an in-progress preload and both managers to let
        // go before the canonical Parakeet job is allowed to start.
        let detached = detachPipeline()
        await detached.load?.value
        for manager in detached.managers { await manager.cleanup() }
        sharedModels = nil
    }

    private func startPipeline(epoch: Int) {
        pipelineStartedAt = Date()
        inputTimes.withLock { $0.removeAll() }
        let (resolved, reason) = liveChoice()
        pipelineChoice = resolved
        guard let choice = resolved else {
            status = .unavailable(reason)
            publish()
            return
        }
        if sharedModels?.choice != choice { sharedModels = nil }
        drops.removeAll(keepingCapacity: true)
        partials.reset()
        speech.removeAll(keepingCapacity: true)
        micQuietSeconds = nil
        silentSeconds.removeAll(keepingCapacity: true)
        currentRemoteVoice = nil
        loadTask = Task { [weak self] in
            guard let self else { return }
            await self.loadAndConsume(choice: choice, epoch: epoch)
        }
    }

    /// The chosen model when it can run live now, or why it cannot.
    private func liveChoice() -> (STTChoice?, String) {
        switch resolve() {
        case .ready(let ready):
            if let reason = liveReason(ready) { return (nil, reason) }
            return (ready, "")
        case .needsChoice(let reason), .unavailable(let reason):
            return (nil, reason)
        }
    }

    private func makeSink(
        input: AudioInput,
        source: Source,
        epoch: Int
    ) -> LiveAudioBufferRelay.Sink {
        let inputTimes = self.inputTimes
        let start = startedAt
        return { [weak self] buffer in
            let now = Date()
            inputTimes.withLock { $0[source] = now }
            if !input.enqueue(AudioPacket(buffer: buffer, end: now.timeIntervalSince(start))) {
                Task { await self?.pipelineOverloaded(source: source, epoch: epoch) }
            }
        }
    }

    private func loadAndConsume(choice: STTChoice, epoch: Int) async {
        async let loadedRemoteDiarizer: RemoteSpeakerDiarizer? = Self.remoteDiarizer()
        do {
            let shared: LiveModels
            if let sharedModels, sharedModels.choice == choice {
                shared = sharedModels.models
            } else {
                shared = try await LiveModels.load(choice)
            }
            guard transcript.epoch == epoch, transcript.isEnabled else { return }
            sharedModels = (choice, shared)

            let micManager = try await shared.recognizer(source: .microphone)
            let systemManager = try await shared.recognizer(source: .system)
            let remoteDiarizer = await loadedRemoteDiarizer
            guard transcript.epoch == epoch, transcript.isEnabled else {
                await micManager.cleanup()
                await systemManager.cleanup()
                return
            }

            await startConsuming(
                mic: AudioInput(), system: AudioInput(), micManager: micManager,
                systemManager: systemManager, remoteDiarizer: remoteDiarizer)
        } catch is CancellationError {
            return
        } catch {
            fail(error.localizedDescription, epoch: epoch)
        }
    }

    /// Attach the sinks only after both recognizers are ready. Buffering
    /// through a cold model load would immediately overload the preview.
    func startConsuming(
        mic: AudioInput, system: AudioInput,
        micManager: LiveRecognizer, systemManager: LiveRecognizer,
        remoteDiarizer: RemoteSpeakerDiarizer?
    ) async {
        let epoch = transcript.epoch
        decodedSomething = [.mic: .init(initialState: false), .system: .init(initialState: false)]
        await installCallback(on: micManager, source: .mic, epoch: epoch)
        await installCallback(on: systemManager, source: .system, epoch: epoch)
        guard transcript.epoch == epoch, transcript.isEnabled else {
            await micManager.cleanup()
            await systemManager.cleanup()
            return
        }
        inputs = [.mic: mic, .system: system]
        managers = [.mic: micManager, .system: systemManager]
        consumerTasks = [
            consume(
                mic, from: .mic, with: micManager,
                spoken: decodedSomething[.mic], epoch: epoch),
            consume(
                system, from: .system, with: systemManager,
                spoken: decodedSomething[.system], epoch: epoch,
                remoteDiarizer: remoteDiarizer),
        ]
        status = .live
        lastConsumedAt = [.mic: Date(), .system: Date()]
        publish()
        attach?(SessionSinks(
            mic: makeSink(input: mic, source: .mic, epoch: epoch),
            system: makeSink(input: system, source: .system, epoch: epoch)))
    }

    /// Whatever speaker model files are on this Mac (the first in
    /// FluidAudio's own order when there are several); which one is not a
    /// setting (owner decision 2026-10-21). With none, the far end stays one
    /// voice, labelled by its channel. Never a download.
    static func remoteDiarizer(
        installed: [LocalSpeakerModel] = LocalSpeakerModel.installed
    ) async -> RemoteSpeakerDiarizer? {
        guard let speaker = installed.first else { return nil }
        do {
            return try RemoteSpeakerDiarizer.load(speaker)
        } catch {
            FileHandle.standardError.write(Data("live speaker model failed to load: \(error)\n".utf8))
            return nil
        }
    }

    private func installCallback(
        on manager: LiveRecognizer,
        source: Source,
        epoch: Int
    ) async {
        guard transcript.epoch == epoch else { return }
        let pulse = decodedSomething[source]
        let generation = (callbackGeneration[source] ?? 0) + 1
        callbackGeneration[source] = generation
        await manager.setPartialCallback { [weak self] text in
            pulse?.withLock { $0 = true }
            Task { await self?.received(text, from: source, epoch: epoch, generation: generation) }
        }
    }

    nonisolated private func consume(
        _ input: AudioInput,
        from source: Source,
        with manager: LiveRecognizer,
        spoken pulse: OSAllocatedUnfairLock<Bool>?,
        epoch: Int,
        remoteDiarizer: RemoteSpeakerDiarizer? = nil
    ) -> Task<Void, Never> {
        Task { [weak self] in
            var activeRemoteDiarizer = remoteDiarizer
            do {
                for await _ in input.ready.stream {
                    for packet in input.drain() {
                        guard !Task.isCancelled else { return }
                        let seconds = Double(packet.buffer.frameLength)
                            / packet.buffer.format.sampleRate
                        if let diarizer = activeRemoteDiarizer {
                            do {
                                if let voice = try diarizer.process(packet.buffer) {
                                    await self?.receivedRemoteVoice(voice, epoch: epoch)
                                }
                            } catch {
                                activeRemoteDiarizer = nil
                                FileHandle.standardError.write(Data(
                                    "remote speaker diarization stopped: \(error)\n".utf8
                                ))
                            }
                        }
                        guard await self?.observeAudio(
                            peak: AudioLevel.peak(of: packet.buffer), seconds: seconds,
                            at: packet.end, from: source, epoch: epoch) == true else { continue }
                        try await manager.process(packet.buffer)
                        let spoken = pulse?.withLock { decoded -> Bool in
                            defer { decoded = false }
                            return decoded
                        } ?? false
                        await self?.decoded(
                            seconds: seconds, spoken: spoken, from: source, epoch: epoch)
                    }
                }
            } catch is CancellationError {
                return
            } catch {
                await self?.fail(error.localizedDescription, epoch: epoch)
            }
        }
    }

    private func received(_ text: String, from source: Source, epoch: Int, generation: Int? = nil) {
        guard transcript.epoch == epoch else { return }
        if let generation, callbackGeneration[source] != generation { return }
        guard let text = partials.text(from: text, for: source.speaker) else { return }
        let timing = speech[source]
        transcript.applyPartial(
            speaker: source.speaker,
            text: text,
            startMilliseconds: timing?.start ?? Int(Date().timeIntervalSince(startedAt) * 1000),
            endMilliseconds: timing?.end,
            voiceID: source == .system ? currentRemoteVoice : nil,
            epoch: epoch
        )
        if generation != nil { publish() } // The finish publishes the final block once.
    }

    private func observeAudio(
        peak: Float?, seconds: Double, at time: TimeInterval, from source: Source, epoch: Int
    ) -> Bool {
        guard transcript.epoch == epoch else { return false }
        // MEETONTRACK-286: never start a decoder on a silent mic. Once started,
        // keep its trailing context so a short reply can still be flushed.
        if source == .mic {
            if let peak, peak < AudioLevel.micAudibleFloor {
                guard let quiet = micQuietSeconds else {
                    lastConsumedAt[source] = Date()
                    recoverFromOverloadIfCaughtUp(epoch: epoch)
                    return false
                }
                micQuietSeconds = quiet + seconds
            } else {
                micQuietSeconds = 0
            }
        }
        if managers[source]?.usesSlidingWindow == true {
            speech[source, default: Speech()].observe(peak: peak, seconds: seconds, at: time)
        }
        guard source == .system, let peak else { return true }
        let now = Date()
        let lost = captureWarnings.lastIndex { $0.reason == "system-audio-lost" }
        if peak > 0.00001 {
            lastSystemSignal = now
            // A warning the recorder raised (it has a cause) is closed only by
            // the recorder: a faint signal here is not the far end heard.
            if let index = lost, captureWarnings[index].ended_at == nil, captureWarnings[index].cause == nil {
                captureWarnings[index].ended_at = ISO8601DateFormatter().string(from: now)
                publish()
            }
        } else if let lastSystemSignal, now.timeIntervalSince(lastSystemSignal) >= 45,
                  lost.map({ captureWarnings[$0].ended_at != nil }) ?? true {
            captureWarnings.append(CaptureWarning(started_at: ISO8601DateFormatter().string(from: lastSystemSignal)))
            publish()
        }
        return true
    }

    /// A real voice change closes the current far-end paragraph even if the
    /// speakers handed over without a pause. The recognizer remains
    /// cumulative; `CumulativePartials` subtracts the closed prefix when the
    /// next callback arrives.
    private func receivedRemoteVoice(_ voice: Int, epoch: Int) {
        guard transcript.epoch == epoch else { return }
        defer { currentRemoteVoice = voice }
        guard let previous = currentRemoteVoice, previous != voice else { return }
        guard transcript.endSegment(speaker: .them, epoch: epoch) else { return }
        partials.close(.them)
        speech[.system] = nil
        publish()
    }

    /// Count audio, never time spent waiting for the recognizer. Token silence
    /// still ends streaming blocks and covers a noisy or unmeasurable signal.
    private func decoded(
        seconds: Double, spoken: Bool, from source: Source, epoch: Int
    ) async {
        guard transcript.epoch == epoch, let manager = managers[source] else { return }
        recoverFromOverloadIfCaughtUp(epoch: epoch)
        lastConsumedAt[source] = Date()
        let silence = spoken ? 0 : (silentSeconds[source] ?? 0) + seconds
        silentSeconds[source] = silence
        guard speech[source]?.paused == true ||
                (source == .mic && (micQuietSeconds ?? 0) >= manager.pauseEndingUtterance) ||
                (silence >= manager.pauseEndingUtterance && transcript.hasPartial(source.speaker))
        else { return }
        await endSegment(on: source, manager: manager, epoch: epoch)
    }

    /// Closes the block and asks the engine to commit, which clears the
    /// accumulation the next block would otherwise be appended to — the whole
    /// meeting decoded again on every chunk, into one paragraph per speaker.
    private func endSegment(on source: Source, manager: LiveRecognizer, epoch: Int) async {
        inputs[source]?.beginFinish()
        // Ignore callbacks queued by the previous decoder state, including
        // finish()'s flush callback. Apply its returned final text exactly once.
        callbackGeneration[source, default: 0] += 1
        do {
            let final = try await manager.finishUtterance()
            guard transcript.epoch == epoch else { return }
            received(final, from: source, epoch: epoch)
            transcript.endSegment(speaker: source.speaker, epoch: epoch)
            partials.reset(source.speaker)
            if source == .mic { micQuietSeconds = nil }
            if manager.usesSlidingWindow { speech[source] = Speech(sinceFinish: 0) }
            silentSeconds[source] = 0
            decodedSomething[source]?.withLock { $0 = false }
            await installCallback(on: manager, source: source, epoch: epoch)
            publish()
        } catch {
            fail(error.localizedDescription, epoch: epoch)
        }
    }

    /// A dropped buffer here and there is what a bounded queue is for. Live
    /// text is a preview, and losing a fifth of a second is preferable to
    /// permanently stopping the transcript. The UI reports sustained pressure
    /// while both consumers continue on the newest available audio.
    private static let dropWindow: TimeInterval = 5
    private static let dropsBeforeGivingUp = 20

    /// Queue pressure alone is not a stalled decoder: slow consumers that
    /// still make progress must not be restarted on every expensive chunk.
    static func decoderStalled(lastConsumedAt: Date, now: Date) -> Bool {
        now.timeIntervalSince(lastConsumedAt) >= 30
    }

    private func pipelineOverloaded(source: Source, epoch: Int) {
        guard transcript.epoch == epoch else { return }
        let now = Date()
        drops.append(now)
        drops.removeAll { now.timeIntervalSince($0) > Self.dropWindow }
        guard drops.count >= Self.dropsBeforeGivingUp else { return }

        // One independent watchdog owns recovery, not every dropped packet.
        guard status != .overloaded else { return }
        status = .overloaded
        publish()
    }

    private func recoverFromOverloadIfCaughtUp(epoch: Int) {
        guard transcript.epoch == epoch, status == .overloaded else { return }
        let now = Date()
        drops.removeAll { now.timeIntervalSince($0) > Self.dropWindow }
        guard drops.isEmpty else { return }
        status = .live
        publish()
    }

    private func fail(_ message: String, epoch: Int) {
        guard transcript.epoch == epoch else { return }
        stopPipeline(releaseSharedModels: false)
        transcript.invalidateActiveEpoch()
        status = .error(message)
        publish()
    }

    private func startHealthWatchdog() {
        healthTask?.cancel()
        healthTask = Task { [weak self] in
            while !Task.isCancelled {
                do { try await Task.sleep(for: .seconds(5)) } catch { return }
                await self?.checkHealth()
            }
        }
    }

    func checkHealth() {
        guard isRecording, transcript.isEnabled else { return }
        // Every tick reads the choice again, so a model saved, adopted, switched
        // or removed mid-call restarts live text within seconds on what is
        // chosen now, without restarting the recording (MEETONTRACK-76).
        let (choice, reason) = liveChoice()
        if choice != pipelineChoice || choice == nil {
            if choice != pipelineChoice {
                stopPipeline(releaseSharedModels: true)
                recoveryPolicy = RecognitionRecoveryPolicy()
                recoveryExhausted = false
                transcript.setEnabled(false)
                let epoch = transcript.setEnabled(true)
                status = .loading
                startPipeline(epoch: epoch)
            } else {
                status = .unavailable(reason)
            }
            publish()
            return
        }
        let now = Date()
        let inputs = inputTimes.withLock { $0 }
        let needsRecovery: Bool
        switch status {
        case .loading:
            needsRecovery = now.timeIntervalSince(pipelineStartedAt)
                >= RecognitionRecoveryPolicy.loadingGrace
        case .live, .overloaded:
            needsRecovery = [Source.mic, .system].contains {
                RecognitionRecoveryPolicy.stalled(
                    inputAt: inputs[$0], consumedAt: lastConsumedAt[$0], now: now)
            }
        case .error:
            needsRecovery = !recoveryExhausted
        default:
            needsRecovery = false
        }
        switch recoveryPolicy.decide(needsRecovery: needsRecovery, now: now) {
        case .retry:
            stopPipeline(releaseSharedModels: true)
            transcript.setEnabled(false)
            let epoch = transcript.setEnabled(true)
            lastConsumedAt = [.mic: now, .system: now]
            status = .loading
            startPipeline(epoch: epoch)
        case .exhausted:
            recoveryExhausted = true
            stopPipeline(releaseSharedModels: true)
            status = .error("Automatic recognition recovery exhausted; audio recording is independent")
        case .healthy, .wait:
            break
        }
        // Export a heartbeat during silence too. No words is not a dead app.
        publish()
    }

    /// Synchronous cancellation keeps toggle/stop deterministic. Manager
    /// cleanup is scheduled separately; shared models are retained across a
    /// temporary disable and released at the end of the recording.
    private func stopPipeline(releaseSharedModels: Bool) {
        currentRemoteVoice = nil
        attach?(nil)
        let detached = detachPipeline()
        let oldManagers = detached.managers
        if !oldManagers.isEmpty {
            Task {
                for manager in oldManagers { await manager.cleanup() }
            }
        }
        if releaseSharedModels { sharedModels = nil }
    }

    private func detachPipeline() -> (
        load: Task<Void, Never>?, managers: [LiveRecognizer]
    ) {
        let oldLoad = loadTask
        oldLoad?.cancel()
        loadTask = nil
        for input in inputs.values { input.ready.continuation.finish() }
        inputs.removeAll(keepingCapacity: false)
        consumerTasks.forEach { $0.cancel() }
        consumerTasks.removeAll(keepingCapacity: false)
        let oldManagers = Array(managers.values)
        managers.removeAll(keepingCapacity: false)
        return (oldLoad, oldManagers)
    }

    private func publish() {
        update?(snapshot)
    }
}
