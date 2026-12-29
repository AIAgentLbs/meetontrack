@preconcurrency import AVFoundation
import Foundation
import os.lock
import Testing

@testable import meetingcopilot

struct LiveTranscriptTests {
    private typealias Input = LiveTranscriptionCoordinator.AudioInput
    private typealias Packet = LiveTranscriptionCoordinator.AudioPacket

    private actor FakeRecognizer: LiveRecognizer {
        nonisolated let usesSlidingWindow: Bool
        nonisolated var pauseEndingUtterance: Double { usesSlidingWindow ? 13 : 2 }
        private let emitsPartial: Bool
        private let duringFinish: @Sendable () -> Void
        private var callback: (@Sendable (String) -> Void)?
        private(set) var frames: [Int] = []
        private(set) var finishes: [Int] = []

        init(windowed: Bool = true, emitsPartial: Bool = false, duringFinish: @escaping @Sendable () -> Void = {}) {
            usesSlidingWindow = windowed
            self.emitsPartial = emitsPartial
            self.duringFinish = duringFinish
        }

        func setPartialCallback(_ callback: @escaping @Sendable (String) -> Void) async {
            self.callback = callback
        }

        func process(_ buffer: sending AVAudioPCMBuffer) async throws {
            frames.append(Int(buffer.frameLength))
            if emitsPartial && frames.count == 1 { callback?("Ready") }
        }

        func finishUtterance() async throws -> String {
            finishes.append(frames.count)
            callback?("late flush callback")
            if finishes.count == 1 { duringFinish() }
            await Task.yield()
            return finishes.count == 2 ? "" : "Ready?"
        }

        func cleanup() async {}
    }

    private func packet(_ milliseconds: Int, endingAt end: Int, loud: Bool = false) throws -> Packet {
        let format = try #require(AVAudioFormat(standardFormatWithSampleRate: 16_000, channels: 1))
        let frames = AVAudioFrameCount(milliseconds * 16)
        let buffer = try #require(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames))
        buffer.frameLength = frames
        buffer.floatChannelData![0].update(repeating: loud ? AudioLevel.speechThreshold : 0, count: Int(frames))
        return Packet(buffer: buffer, end: Double(end) / 1000)
    }

    private func waitForAudio(_ ready: () async -> Bool) async throws {
        for _ in 0..<200 {
            if await ready() { return }
            try await Task.sleep(for: .milliseconds(10))
        }
        let completed = await ready()
        try #require(completed)
    }

    @Test("A near-silent mic cannot start either decoder, but a brief soft reply can")
    func quietMic() async throws {
        for windowed in [true, false] {
            let coordinator = LiveTranscriptionCoordinator(resolve: { .unavailable("fixture") })
            await coordinator.beginRecording(enabled: true, update: { _ in }, attach: { _ in })
            let mic = Input(), system = Input()
            let local = FakeRecognizer(windowed: windowed, emitsPartial: true)
            let remote = FakeRecognizer(windowed: windowed, emitsPartial: true)
            await coordinator.startConsuming(
                mic: mic, system: system, micManager: local, systemManager: remote, remoteDiarizer: nil)
            let quiet = try packet(200, endingAt: 200)
            quiet.buffer.floatChannelData![0][0] = AudioLevel.micAudibleFloor / 2
            #expect(mic.enqueue(quiet))
            let far = try packet(200, endingAt: 200)
            #expect(system.enqueue(far))
            let reply = try packet(80, endingAt: 280)
            reply.buffer.floatChannelData![0][0] = AudioLevel.micAudibleFloor
            #expect(mic.enqueue(reply))
            try await waitForAudio { await coordinator.snapshot.entries.count == 2 }
            let frames = await local.frames
            #expect(frames == [Int(reply.buffer.frameLength)])
            let tail = try packet(windowed ? 13_000 : 2_000, endingAt: 13_280)
            #expect(mic.enqueue(tail))
            try await waitForAudio { await local.finishes.count == 1 }
            await coordinator.finishRecording()
        }
    }

    @Test("A windowed short reply flushes once at 1.2 s, with capture times and no lost restart audio")
    func shortReplyBeforeFirstWindow() async throws {
        let coordinator = LiveTranscriptionCoordinator(resolve: { .unavailable("fixture") })
        await coordinator.beginRecording(enabled: true, update: { _ in }, attach: { _ in })
        let mic = Input(), system = Input()
        let burst = try (1...60).map {
            try packet($0.isMultiple(of: 2) ? 11 : 9, endingAt: 5_000 + $0 * 10, loud: true)
        } + [packet(1_200, endingAt: 6_800), packet(250, endingAt: 7_050), packet(3_000, endingAt: 10_050)]
        let recognizer = FakeRecognizer {
            for packet in burst { #expect(system.enqueue(packet)) }
        }
        await coordinator.startConsuming(
            mic: mic, system: system, micManager: FakeRecognizer(), systemManager: recognizer,
            remoteDiarizer: nil)
        // The acoustic copy is decoded first but starts after the system voice.
        let echo = try [packet(400, endingAt: 3_900, loud: true), packet(1_200, endingAt: 5_100)]
        for packet in echo { #expect(mic.enqueue(packet)) }
        try await waitForAudio { await coordinator.snapshot.entries.count == 1 }
        let first = try [
            packet(20, endingAt: 320, loud: true), packet(1_680, endingAt: 2_000),
            packet(300, endingAt: 2_300, loud: true), packet(1_100, endingAt: 3_400),
            packet(400, endingAt: 3_800, loud: true), packet(1_200, endingAt: 5_000),
        ]
        for packet in first { #expect(system.enqueue(packet)) }
        try await waitForAudio { await recognizer.frames.count == first.count + burst.count }
        let frames = await recognizer.frames
        let finishes = await recognizer.finishes
        #expect(frames == (first + burst).map { Int($0.buffer.frameLength) })
        #expect(finishes == [6, 68]) // The second flush waits out the per-side cost limit.
        let snapshot = await coordinator.snapshot
        #expect(snapshot.status == .live)
        #expect(snapshot.entries == [
            .speech(.init(speaker: .them, text: "Ready?", startMilliseconds: 2_000,
                          endMilliseconds: 3_800, isProvisional: false)),
            .speech(.init(speaker: .you, text: "Ready?", startMilliseconds: 3_500,
                          endMilliseconds: 3_900, isProvisional: false)),
        ])
        let segments = snapshot.entries.compactMap { entry -> Transcript.Segment? in
            guard case .speech(let block) = entry, let end = block.endMilliseconds else { return nil }
            return Transcript.Segment(speaker: block.speaker == .them ? "them" : "me",
                                      start_ms: block.startMilliseconds, end_ms: end, text: block.text)
        }
        #expect(EchoFilter.dropEchoes(segments).map(\.speaker) == ["them"])
        await coordinator.finishRecording()
    }

    @Test("Token silence still closes noisy windows at 13 s and streaming blocks at 2 s")
    func tokenPauseFallback() async throws {
        for windowed in [true, false] {
            let coordinator = LiveTranscriptionCoordinator(resolve: { .unavailable("fixture") })
            await coordinator.beginRecording(enabled: true, update: { _ in }, attach: { _ in })
            let mic = Input()
            let recognizer = FakeRecognizer(windowed: windowed, emitsPartial: true)
            await coordinator.startConsuming(
                mic: mic, system: Input(), micManager: recognizer, systemManager: FakeRecognizer(),
                remoteDiarizer: nil)
            let first = try packet(200, endingAt: 3_000, loud: true)
            #expect(mic.enqueue(first))
            try await waitForAudio { await coordinator.snapshot.entries.count == 1 }
            let limit = windowed ? 13 : 2
            for second in 1...limit {
                let buffer = try packet(1_000, endingAt: 3_000 + second * 1_000, loud: windowed)
                #expect(mic.enqueue(buffer))
            }
            try await waitForAudio {
                guard case .speech(let block) = await coordinator.snapshot.entries.first else { return false }
                return !block.isProvisional
            }
            let finishes = await recognizer.finishes
            #expect(finishes == [limit + 1])
            let snapshot = await coordinator.snapshot
            guard case .speech(let block) = snapshot.entries.first else {
                Issue.record("Missing final block")
                return
            }
            #expect(!block.isProvisional)
            #expect(block.text == "Ready?")
            if windowed {
                #expect(block.startMilliseconds == 2_800)
                #expect(block.endMilliseconds == 16_000)
            }
            await coordinator.finishRecording()
        }
    }

    @Test("A decoder reset keeps a repeated phrase and leaves the other channel intact")
    func partialsAcrossUtterances() {
        var partials = CumulativePartials()
        #expect(partials.text(from: "Please continue", for: .you) == "Please continue")
        partials.close(.you)
        #expect(partials.text(from: "Первая реплика", for: .them) == "Первая реплика")
        partials.close(.them)
        partials.reset(.you)
        #expect(partials.text(from: "Please continue", for: .you) == "Please continue")
        #expect(partials.text(from: "Первая реплика Вторая реплика", for: .them) == "Вторая реплика")
    }
    @Test("Overload never detaches recognition audio sinks")
    func overloadKeepsRecognitionInput() {
        #expect(!LiveRecognitionStatus.overloaded.shouldDetachAudioSinks)
        #expect(!LiveRecognitionStatus.live.shouldDetachAudioSinks)
        #expect(LiveRecognitionStatus.error("failed").shouldDetachAudioSinks)
    }

    @Test("Recognition health uses input/consumption and bounded retries, not word count")
    func recognitionWatchdogPolicy() {
        let now = Date(timeIntervalSince1970: 1000)
        #expect(!RecognitionRecoveryPolicy.stalled(inputAt: now, consumedAt: now, now: now))
        #expect(RecognitionRecoveryPolicy.stalled(inputAt: now, consumedAt: now.addingTimeInterval(-40), now: now))
        #expect(!RecognitionRecoveryPolicy.stalled(inputAt: nil, consumedAt: now.addingTimeInterval(-100), now: now))
        var policy = RecognitionRecoveryPolicy()
        #expect(policy.decide(needsRecovery: true, now: now) == .retry)
        #expect(policy.decide(needsRecovery: true, now: now.addingTimeInterval(5)) == .wait)
        #expect(policy.decide(needsRecovery: true, now: now.addingTimeInterval(90)) == .retry)
        #expect(policy.decide(needsRecovery: true, now: now.addingTimeInterval(180)) == .retry)
        #expect(policy.decide(needsRecovery: true, now: now.addingTimeInterval(270)) == .exhausted)
    }
    @Test("Stalled recognition is distinguished from slow but progressing consumers")
    func stalledDecoderDeadline() {
        let start = Date(timeIntervalSince1970: 1000)
        #expect(!LiveTranscriptionCoordinator.decoderStalled(lastConsumedAt: start, now: start.addingTimeInterval(29.9)))
        #expect(LiveTranscriptionCoordinator.decoderStalled(lastConsumedAt: start, now: start.addingTimeInterval(30)))
        #expect(!LiveTranscriptionCoordinator.decoderStalled(lastConsumedAt: start.addingTimeInterval(25), now: start.addingTimeInterval(30)))
    }

    @Test("Recognition restart retains speech but rejects the old consumer epoch")
    func recognitionRestartPreservesMeeting() {
        var state = LiveTranscriptState()
        let oldEpoch = state.beginRecording(enabled: true)
        state.applyPartial(speaker: .you, text: "До перезапуска", startMilliseconds: 100, epoch: oldEpoch)
        state.setEnabled(false)
        let newEpoch = state.setEnabled(true)
        state.applyPartial(speaker: .you, text: "Устаревший callback", startMilliseconds: 200, epoch: oldEpoch)
        #expect(newEpoch != oldEpoch)
        #expect(state.entries.count == 2)
        guard case .speech(let block) = state.entries.first else {
            Issue.record("Speech lost on recognition restart")
            return
        }
        #expect(block.text == "До перезапуска")
        #expect(!block.isProvisional)
    }

    @Test("Live transcription is opt-in")
    func configDefaultsOff() {
        #expect(!Config.liveTranscriptionEnabled(in: nil))
        #expect(!Config.liveTranscriptionEnabled(in: [:]))
        #expect(Config.liveTranscriptionEnabled(in: [
            "live_transcription": ["enabled": true]
        ]))
    }

    @Test("Remote diarization chooses a clear voice and rejects silence or overlap")
    func remoteVoicePrediction() {
        #expect(RemoteSpeakerDiarizer.dominantVoice(
            predictions: [
                0.08, 0.75, 0.05,
                0.06, 0.82, 0.04,
                0.05, 0.79, 0.07,
            ],
            speakerCount: 3
        ) == 1)
        #expect(RemoteSpeakerDiarizer.dominantVoice(
            predictions: [0.12, 0.10, 0.09], speakerCount: 3
        ) == nil)
        #expect(RemoteSpeakerDiarizer.dominantVoice(
            predictions: [0.61, 0.58, 0.04], speakerCount: 3
        ) == nil)
    }

    @Test("A far-end block keeps its acoustic voice slot")
    func remoteVoiceStoredOnBlock() {
        var state = LiveTranscriptState()
        let epoch = state.beginRecording(enabled: true)
        state.applyPartial(
            speaker: .them, text: "Первый голос", startMilliseconds: 100,
            voiceID: 2, epoch: epoch)
        state.applyPartial(
            speaker: .them, text: "Первый голос продолжает", startMilliseconds: 200,
            voiceID: 2, epoch: epoch)
        guard case .speech(let block) = state.entries.first else {
            Issue.record("Expected a speech block")
            return
        }
        #expect(block.voiceID == 2)
    }

    @Test("A cumulative partial revises one block instead of duplicating it")
    func partialRevision() {
        var state = LiveTranscriptState()
        let epoch = state.beginRecording(enabled: true)

        state.applyPartial(
            speaker: .you, text: "Привет", startMilliseconds: 100, epoch: epoch)
        state.applyPartial(
            speaker: .you, text: "Привет, мир", startMilliseconds: 100, epoch: epoch)

        #expect(state.entries == [
            .speech(.init(
                speaker: .you,
                text: "Привет, мир",
                startMilliseconds: 100,
                isProvisional: true
            ))
        ])
    }

    @Test("A pause closes the block and the next words open another")
    func pauseEndsABlock() {
        var state = LiveTranscriptState()
        let epoch = state.beginRecording(enabled: true)

        state.applyPartial(
            speaker: .you, text: "Привет", startMilliseconds: 100, epoch: epoch)
        let closed = state.endSegment(speaker: .you, epoch: epoch)
        #expect(closed)
        state.applyPartial(
            speaker: .you, text: "Как дела", startMilliseconds: 9_000, epoch: epoch)

        #expect(state.entries == [
            .speech(.init(
                speaker: .you,
                text: "Привет",
                startMilliseconds: 100,
                isProvisional: false
            )),
            .speech(.init(
                speaker: .you,
                text: "Как дела",
                startMilliseconds: 9_000,
                isProvisional: true
            )),
        ])
    }

    @Test("Closing twice, or in a stale epoch, closes nothing")
    func endSegmentIsIdempotent() {
        var state = LiveTranscriptState()
        let epoch = state.beginRecording(enabled: true)
        state.applyPartial(
            speaker: .them, text: "Слово", startMilliseconds: 10, epoch: epoch)

        let closed = state.endSegment(speaker: .them, epoch: epoch)
        let again = state.endSegment(speaker: .them, epoch: epoch)
        let otherSide = state.endSegment(speaker: .you, epoch: epoch)
        let stale = state.endSegment(speaker: .them, epoch: epoch - 1)
        #expect(closed)
        #expect(!again)
        #expect(!otherSide)
        #expect(!stale)
        #expect(state.entries.count == 1)
    }

    @Test("The running transcript is split at the block already on screen")
    func cumulativePartialsSplit() {
        var partials = CumulativePartials()

        let first = partials.text(from: "Привет", for: .you)
        let revised = partials.text(from: "Привет, мир", for: .you)
        partials.close(.you)

        // Still decoded before the engine was asked to commit: the closed text
        // comes back, sometimes with the full stop that ended it.
        let stale = partials.text(from: "Привет, мир", for: .you)
        let staleWithStop = partials.text(from: "Привет, мир.", for: .you)
        let carriedOver = partials.text(from: "Привет, мир. Как дела", for: .you)
        // And once the engine has cleared its own accumulation, the report is
        // the new block from the first word — never from the full stop that
        // ended the block before it.
        let afterCommit = partials.text(from: ". Как дела, друг", for: .you)
        let nothingButAStop = partials.text(from: ".", for: .them)
        // The other side keeps its own reckoning.
        let otherSide = partials.text(from: "Привет, мир", for: .them)

        #expect(first == "Привет")
        #expect(revised == "Привет, мир")
        #expect(stale == nil)
        #expect(staleWithStop == nil)
        #expect(carriedOver == "Как дела")
        #expect(afterCommit == "Как дела, друг")
        #expect(nothingButAStop == nil)
        #expect(otherSide == "Привет, мир")
    }

    @Test("Disabling freezes text and re-enabling starts a marked epoch")
    func disableAndResume() {
        var state = LiveTranscriptState()
        let first = state.beginRecording(enabled: true)
        state.applyPartial(
            speaker: .them, text: "До паузы", startMilliseconds: 500, epoch: first)

        _ = state.setEnabled(false)
        let second = state.setEnabled(true)
        state.applyPartial(
            speaker: .them, text: "После паузы", startMilliseconds: 4_000, epoch: second)

        #expect(state.entries == [
            .speech(.init(
                speaker: .them,
                text: "До паузы",
                startMilliseconds: 500,
                isProvisional: false
            )),
            .resumed,
            .speech(.init(
                speaker: .them,
                text: "После паузы",
                startMilliseconds: 4_000,
                isProvisional: true
            )),
        ])
    }

    @Test("A late result from a disabled epoch is ignored")
    func staleResult() {
        var state = LiveTranscriptState()
        let stale = state.beginRecording(enabled: true)
        _ = state.setEnabled(false)
        let current = state.setEnabled(true)

        state.applyPartial(
            speaker: .you, text: "Старое", startMilliseconds: 100, epoch: stale)
        state.applyPartial(
            speaker: .you, text: "Новое", startMilliseconds: 200, epoch: current)

        #expect(state.entries == [
            .speech(.init(
                speaker: .you,
                text: "Новое",
                startMilliseconds: 200,
                isProvisional: true
            ))
        ])
    }

    @Test("A failed live pipeline invalidates callbacks without changing the saved choice")
    func failedPipelineEpoch() {
        var state = LiveTranscriptState()
        let failed = state.beginRecording(enabled: true)
        state.applyPartial(
            speaker: .you, text: "Before failure", startMilliseconds: 10, epoch: failed)

        state.invalidateActiveEpoch()
        state.applyPartial(
            speaker: .you, text: "Late callback", startMilliseconds: 20, epoch: failed)

        #expect(state.isEnabled)
        #expect(state.entries == [
            .speech(.init(
                speaker: .you,
                text: "Before failure",
                startMilliseconds: 10,
                isProvisional: false
            ))
        ])
    }

    @Test("The recorder relay owns its buffer and closes during recording pause")
    func audioRelayCopyAndGate() throws {
        let format = try #require(AVAudioFormat(
            commonFormat: .pcmFormatFloat32,
            sampleRate: 48_000,
            channels: 1,
            interleaved: false
        ))
        let source = try #require(AVAudioPCMBuffer(pcmFormat: format, frameCapacity: 2))
        source.frameLength = 2
        source.floatChannelData![0][0] = 0.25
        source.floatChannelData![0][1] = -0.5

        let received = OSAllocatedUnfairLock(initialState: [[Float]]())
        let relay = LiveAudioBufferRelay()
        relay.install { buffer in
            received.withLock { values in
                values.append(Array(UnsafeBufferPointer(
                    start: buffer.floatChannelData![0], count: Int(buffer.frameLength))))
            }
        }

        #expect(relay.forward(source))
        source.floatChannelData![0][0] = 1
        #expect(received.withLock { $0 } == [[0.25, -0.5]])

        relay.isPaused = true
        #expect(!relay.forward(source))
        #expect(received.withLock { $0.count } == 1)

        relay.isPaused = false
        #expect(relay.forward(source))
        #expect(received.withLock { $0.count } == 2)

        relay.install(nil)
        #expect(!relay.forward(source))
    }

    @Test("A Nemotron ship is ready only with metadata, tokenizer, encoder and a decoder")
    func nemotronShipReadiness() throws {
        let ship = FileManager.default.temporaryDirectory
            .appendingPathComponent("meetingcopilot-live-model-test-\(UUID().uuidString)")
        defer { try? FileManager.default.removeItem(at: ship) }
        #expect(!LocalSTTModel.nemotronVariantReady(at: ship))

        try FileManager.default.createDirectory(
            at: ship.appendingPathComponent("encoder.mlmodelc"), withIntermediateDirectories: true)
        try Data("{}".utf8).write(to: ship.appendingPathComponent("metadata.json"))
        try Data("{}".utf8).write(to: ship.appendingPathComponent("tokenizer.json"))
        #expect(!LocalSTTModel.nemotronVariantReady(at: ship))

        try FileManager.default.createDirectory(
            at: ship.appendingPathComponent("decoder_joint.mlmodelc"), withIntermediateDirectories: true)
        #expect(LocalSTTModel.nemotronVariantReady(at: ship))
    }

    @Test("Enabling without a downloaded model fails safely and leaves recording independent")
    func missingModelDoesNotCreateSinks() async {
        let coordinator = LiveTranscriptionCoordinator(
            resolve: { .needsChoice(STTChoice.needsChoiceMessage) })

        let attached = OSAllocatedUnfairLock<Bool>(initialState: false)
        await coordinator.beginRecording(
            enabled: true,
            update: { _ in },
            attach: { sinks in attached.withLock { $0 = $0 || sinks != nil } })
        let snapshot = await coordinator.snapshot

        #expect(attached.withLock { $0 } == false)
        #expect(snapshot.isEnabled)
        #expect(snapshot.status == .unavailable(STTChoice.needsChoiceMessage))
        #expect(snapshot.entries.isEmpty)
    }

    @Test("A speech choice that changes mid-recording is read again without restarting it")
    func unavailableChoiceIsReadAgainWhileRecording() async {
        let reason = OSAllocatedUnfairLock(initialState: STTChoice.needsChoiceMessage)
        let coordinator = LiveTranscriptionCoordinator(resolve: { .unavailable(reason.withLock { $0 }) })
        let attached = OSAllocatedUnfairLock<Bool>(initialState: false)
        await coordinator.beginRecording(
            enabled: true,
            update: { _ in },
            attach: { sinks in attached.withLock { $0 = $0 || sinks != nil } })
        reason.withLock { $0 = "the chosen model is still downloading" }
        await coordinator.checkHealth()
        let snapshot = await coordinator.snapshot

        #expect(snapshot.isRecording)
        #expect(snapshot.status == .unavailable("the chosen model is still downloading"))
        #expect(attached.withLock { $0 } == false)
        await coordinator.finishRecording()
    }

    @Test("A different choice saved mid-recording restarts live text on it, past the retry cooldown")
    func switchedChoiceRestartsTheLivePipeline() async throws {
        // An id no adapter runs: loading fails fast, no model files touched.
        let chosen = OSAllocatedUnfairLock(initialState: STTChoice(engine: "fluidaudio", model: "first-test-model", language: "en"))
        let coordinator = LiveTranscriptionCoordinator(
            resolve: { .ready(chosen.withLock { $0 }) }, liveReason: { _ in nil })
        // Every pipeline stop detaches the sinks: a restart shows up as more detaches.
        let detaches = OSAllocatedUnfairLock(initialState: 0)
        func settled() async throws -> Int {
            for _ in 0..<100 {
                if case .error = await coordinator.snapshot.status { break }
                try await Task.sleep(for: .milliseconds(20))
            }
            return detaches.withLock { $0 }
        }
        await coordinator.beginRecording(
            enabled: true, update: { _ in }, attach: { sinks in if sinks == nil { detaches.withLock { $0 += 1 } } })
        _ = try await settled()
        await coordinator.checkHealth()  // the one retry; the next would wait out the cooldown
        let afterRetry = try await settled()
        await coordinator.checkHealth()
        #expect(try await settled() == afterRetry, "the same choice waits out the cooldown")
        chosen.withLock { $0 = STTChoice(engine: "fluidaudio", model: "second-test-model", language: "en") }
        await coordinator.checkHealth()
        #expect(try await settled() > afterRetry, "a new choice restarts at once")
        await coordinator.finishRecording()
    }

    @Test("Ending the recording releases everything the closures captured")
    func finishRecordingReleasesTheCapturedSession() async {
        // AppController's closures capture the recording session. The live
        // coordinator outlives it, so retaining either closure retains the
        // mic engine and an explicitly enabled voice route after Stop.
        final class Token: Sendable {}
        let coordinator = LiveTranscriptionCoordinator(
            resolve: { .needsChoice(STTChoice.needsChoiceMessage) })

        weak var captured: Token?
        do {
            let token = Token()
            captured = token
            await coordinator.beginRecording(
                enabled: false,
                update: { _ in _ = token },
                attach: { _ in _ = token })
        }
        #expect(captured != nil)

        await coordinator.finishRecording()
        #expect(captured == nil)
    }

    @Test("The transcript folds away when the meeting ends, and a link brings it back")
    func transcriptVisibilityAcrossTheEndOfAMeeting() {
        func snapshot(
            recording: Bool,
            status: LiveTranscriptionCoordinator.Status,
            text: Bool
        ) -> LiveTranscriptionCoordinator.Snapshot {
            var state = LiveTranscriptState()
            state.beginRecording(enabled: true)
            if text {
                state.applyPartial(
                    speaker: .you, text: "so we agreed", startMilliseconds: 0,
                    epoch: state.epoch)
            }
            return LiveTranscriptionCoordinator.Snapshot(
                isRecording: recording, isEnabled: true, entries: state.entries,
                status: status)
        }

        // Nothing said yet, but the model is loading: the box is there so the
        // first words do not push the window taller under the reader's hands.
        #expect(StatusWindow.liveTextVisibility(
            for: snapshot(recording: true, status: .loading, text: false),
            revealed: false
        ) == .init(showsTranscript: true, showsRevealLink: false))

        #expect(StatusWindow.liveTextVisibility(
            for: snapshot(recording: true, status: .live, text: true),
            revealed: false
        ) == .init(showsTranscript: true, showsRevealLink: false))

        // The meeting is over: the box goes, the link stays.
        #expect(StatusWindow.liveTextVisibility(
            for: snapshot(recording: false, status: .idle, text: true),
            revealed: false
        ) == .init(showsTranscript: false, showsRevealLink: true))

        #expect(StatusWindow.liveTextVisibility(
            for: snapshot(recording: false, status: .idle, text: true),
            revealed: true
        ) == .init(showsTranscript: true, showsRevealLink: true))

        // A recording that produced no live text at all offers nothing to
        // reveal, so the section stays a single row.
        #expect(StatusWindow.liveTextVisibility(
            for: snapshot(recording: false, status: .idle, text: false),
            revealed: true
        ) == .init(showsTranscript: false, showsRevealLink: false))
    }

    @Test("The downloaded model runs both shared live streams end to end")
    func downloadedModelDualStreamIntegration() async throws {
        guard ProcessInfo.processInfo.environment["MEETINGCOPILOT_RUN_LIVE_MODEL_TEST"] == "1" else {
            return
        }
        let audioPath = try #require(
            ProcessInfo.processInfo.environment["MEETINGCOPILOT_LIVE_TEST_AUDIO"])
        guard case .ready(let choice) = Config.speechRecognition() else {
            Issue.record("choose a local speech model in Getting started first")
            return
        }
        #expect(LiveModels.unavailableReason(choice) == nil)

        let updates = OSAllocatedUnfairLock<LiveTranscriptionCoordinator.Snapshot?>(
            initialState: nil)
        let attached = OSAllocatedUnfairLock<LiveTranscriptionCoordinator.SessionSinks?>(
            initialState: nil)
        let coordinator = LiveTranscriptionCoordinator()
        await coordinator.beginRecording(
            enabled: true,
            update: { snapshot in updates.withLock { $0 = snapshot } },
            attach: { sinks in attached.withLock { $0 = sinks } })

        // The sinks are handed over only once the model is loaded and its
        // consumers are running — the recorders must never feed a queue that
        // nobody is reading yet.
        for _ in 0..<600 where attached.withLock({ $0 }) == nil {
            try await Task.sleep(for: .milliseconds(50))
        }
        let sinks = try #require(attached.withLock { $0 })

        func readFixture(_ path: String) throws -> AVAudioPCMBuffer {
            let file = try AVAudioFile(forReading: URL(fileURLWithPath: path))
            let frames = AVAudioFrameCount(file.length)
            let buffer = try #require(AVAudioPCMBuffer(
                pcmFormat: file.processingFormat, frameCapacity: frames))
            try file.read(into: buffer)
            return buffer
        }
        // The recorders hand over what their taps give them, a fraction of a
        // second at a time, and the pause between blocks is measured in the
        // audio that goes by: feeding whole files in one buffer would be a
        // different pipeline from the one being tested.
        // Twice realtime rather than all at once: the queue between the sinks
        // and the model holds a few seconds, and a test that fills it in one go
        // is testing the overload path instead.
        func feed(_ buffer: AVAudioPCMBuffer, to sink: LiveAudioBufferRelay.Sink) async throws {
            let slice = AVAudioFrameCount(buffer.format.sampleRate / 10)
            var offset = AVAudioFrameCount(0)
            while offset < buffer.frameLength {
                let frames = min(slice, buffer.frameLength - offset)
                let piece = try #require(
                    AVAudioPCMBuffer(pcmFormat: buffer.format, frameCapacity: frames))
                piece.frameLength = frames
                for channel in 0..<Int(buffer.format.channelCount) {
                    guard let source = buffer.floatChannelData?[channel],
                          let destination = piece.floatChannelData?[channel]
                    else { continue }
                    destination.update(from: source + Int(offset), count: Int(frames))
                }
                sink(piece)
                offset += frames
                try await Task.sleep(for: .milliseconds(50))
            }
        }
        try await feed(try readFixture(audioPath), to: sinks.mic)
        try await feed(try readFixture(audioPath), to: sinks.system)

        // A cold CoreML preload can take 10–15 seconds even though inference
        // itself is much faster than realtime. The recorders queue audio while
        // that happens, so the integration test must wait for load + decode.
        for _ in 0..<600 {
            let speakers = updates.withLock { snapshot in
                Set((snapshot?.entries ?? []).compactMap { entry in
                    if case .speech(let block) = entry { return block.speaker }
                    return nil
                })
            }
            if speakers == [.you, .them] { break }
            try await Task.sleep(for: .milliseconds(50))
        }

        let snapshot = try #require(updates.withLock { $0 })
        let blocks = snapshot.entries.compactMap { entry -> LiveTranscriptState.Block? in
            if case .speech(let block) = entry { return block }
            return nil
        }
        #expect(Set(blocks.map(\.speaker)) == [.you, .them])
        #expect(blocks.allSatisfy { !$0.text.isEmpty })

        // Three seconds of silence, then more speech. The engine goes on
        // reporting the whole session's transcript, so what is checked here is
        // that the pause was noticed on both sides and the words after it
        // opened blocks of their own instead of growing the first two.
        let secondPath = ProcessInfo.processInfo.environment["MEETINGCOPILOT_LIVE_TEST_AUDIO_2"]
            ?? audioPath
        func silence(like example: AVAudioPCMBuffer, seconds: Double) throws
            -> AVAudioPCMBuffer
        {
            let frames = AVAudioFrameCount(example.format.sampleRate * seconds)
            let buffer = try #require(
                AVAudioPCMBuffer(pcmFormat: example.format, frameCapacity: frames))
            buffer.frameLength = frames
            for channel in 0..<Int(buffer.format.channelCount) {
                buffer.floatChannelData?[channel].update(
                    repeating: 0, count: Int(frames))
            }
            return buffer
        }
        let quiet = try silence(like: try readFixture(audioPath), seconds: 3)
        try await feed(quiet, to: sinks.mic)
        try await feed(quiet, to: sinks.system)
        try await feed(try readFixture(secondPath), to: sinks.mic)
        try await feed(try readFixture(secondPath), to: sinks.system)

        for _ in 0..<600 {
            let counts = blocksBySpeaker(updates).mapValues(\.count)
            if (counts[.you] ?? 0) >= 2, (counts[.them] ?? 0) >= 2 { break }
            try await Task.sleep(for: .milliseconds(50))
        }

        let split = blocksBySpeaker(updates)
        #expect((split[.you]?.count ?? 0) >= 2)
        #expect((split[.them]?.count ?? 0) >= 2)
        for blocks in split.values {
            // The block the pause closed keeps its own words: the report the
            // engine repeats must not come back as the opening of the next.
            #expect(blocks.dropLast().allSatisfy { !$0.isProvisional })
            for (earlier, later) in zip(blocks, blocks.dropFirst()) {
                #expect(!later.text.hasPrefix(earlier.text))
            }
        }
        await coordinator.finishRecording()
    }

    private func blocksBySpeaker(
        _ updates: OSAllocatedUnfairLock<LiveTranscriptionCoordinator.Snapshot?>
    ) -> [LiveTranscriptState.Speaker: [LiveTranscriptState.Block]] {
        let entries = updates.withLock { $0?.entries } ?? []
        return Dictionary(grouping: entries.compactMap { entry in
            if case .speech(let block) = entry { return block }
            return nil
        }, by: \.speaker)
    }
}
