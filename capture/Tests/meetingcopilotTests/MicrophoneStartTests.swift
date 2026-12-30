import AVFoundation
import Foundation
import Testing

@testable import meetingcopilot

/// MEETONTRACK-189 P0-4: a microphone start that hangs froze the whole app
/// for about 16 minutes (2026.11.23-1235). The start now runs off the main
/// thread behind a watchdog, after the microphone grant is checked.
struct MicrophoneStartTests {
    private final class Counter: @unchecked Sendable {
        private let lock = NSLock()
        private var value = 0
        func bump() { lock.lock(); value += 1; lock.unlock() }
        var count: Int { lock.lock(); defer { lock.unlock() }; return value }
    }

    @Test("A denied microphone is not started at all")
    func deniedIsNotStarted() async {
        let calls = Counter()
        let result = await RecordingSession.startMicrophone(
            status: .denied, requestAccess: { true }, timeout: 1,
            start: { calls.bump() }, late: { _ in })
        #expect(result == .denied)
        #expect(calls.count == 0)
    }

    @Test("An unanswered grant is asked for first; a refusal means no start")
    func notDeterminedAsksFirst() async {
        let calls = Counter()
        let refused = await RecordingSession.startMicrophone(
            status: .notDetermined, requestAccess: { false }, timeout: 1,
            start: { calls.bump() }, late: { _ in })
        #expect(refused == .denied)
        #expect(calls.count == 0)

        let granted = await RecordingSession.startMicrophone(
            status: .notDetermined, requestAccess: { true }, timeout: 1,
            start: { calls.bump() }, late: { _ in })
        #expect(granted == .started)
        #expect(calls.count == 1)
    }

    @Test("A hanging start times out, and its late result is still handed back")
    func hangingStartTimesOut() async {
        let late = Counter()
        // .timedOut itself proves the watchdog answered before the 3 s start
        // did; wall-clock bounds are left out because the parallel suite can
        // delay resuming this test by seconds.
        let result = await RecordingSession.startMicrophone(
            status: .authorized, requestAccess: { true }, timeout: 0.2,
            start: { Thread.sleep(forTimeInterval: 3) },
            late: { error in if error == nil { late.bump() } })
        #expect(result == .timedOut)
        for _ in 0..<100 where late.count == 0 { try? await Task.sleep(for: .milliseconds(100)) }
        #expect(late.count == 1)
    }

    @Test("A start that throws is reported as a failure")
    func throwingStartFails() async {
        struct Boom: Error {}
        let result = await RecordingSession.startMicrophone(
            status: .authorized, requestAccess: { true }, timeout: 1,
            start: { throw Boom() }, late: { _ in })
        guard case .failed = result else {
            Issue.record("expected .failed, got \(result)")
            return
        }
    }

    /// P3-7: the folder of a start that recorded nothing was left behind as
    /// invisible litter.
    @Test("A failed start's folder is removed only when it holds no audio")
    func emptyFolderIsRemoved() throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("mic-start-\(UUID().uuidString)", isDirectory: true)
        defer { try? FileManager.default.removeItem(at: root) }
        let empty = root.appendingPathComponent("2026.01.02-0304", isDirectory: true)
        let kept = root.appendingPathComponent("2026.01.02-0305", isDirectory: true)
        for dir in [empty, kept] {
            try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            try Data(count: 4096).write(to: dir.appendingPathComponent("system.caf"))
            try Data(count: 4096).write(to: dir.appendingPathComponent("mic.caf"))
            try Data("{}".utf8).write(to: dir.appendingPathComponent(".recording.json"))
        }
        try Data(count: 64_000).write(to: kept.appendingPathComponent("mic.caf"))

        #expect(RecordingSession.removeIfNothingRecorded(empty))
        #expect(!RecordingSession.removeIfNothingRecorded(kept))
        #expect(!FileManager.default.fileExists(atPath: empty.path))
        #expect(FileManager.default.fileExists(atPath: kept.path))
    }

    /// Review rounds 1-2: a denied microphone left mic.caf listed but never
    /// written, and transcription stopped on it instead of reading the far end.
    @Test("Recovery lists only the tracks that were written, and the report names the missing mic")
    @MainActor
    func unwrittenMicTrack() throws {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("unwritten-\(UUID().uuidString)", isDirectory: true)
        let dir = root.appendingPathComponent("2026.01.02-0306", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        try Data(repeating: 0x41, count: 8192).write(to: dir.appendingPathComponent("system.caf"))
        try JSONSerialization.data(withJSONObject: [
            "pid": 999_999, "started": "2026-01-02T03:06:00Z",
            "files": ["mic": "mic.caf", "system": "system.caf"],
        ]).write(to: dir.appendingPathComponent(".recording.json"))

        #expect(RecordingSession.recoverInterrupted(root: root).count == 1)
        let meta = try JSONSerialization.jsonObject(
            with: Data(contentsOf: dir.appendingPathComponent("meta.json"))) as? [String: Any]
        #expect(meta?["files"] as? [String: String] == ["system": "system.caf"])
        #expect(RecordingSession.captureProblems(
            expectsFarEnd: true, micHeard: false, farEnd: nil, micRecorded: false) == ["mic_not_recorded"])
    }

    @Test("Only tracks that wrote audio reach transcription")
    func oneTrack() {
        #expect(RecordingSession.recordedFiles(mic: true, system: false) == ["mic": "mic.caf"])
        #expect(RecordingSession.recordedFiles(mic: false, system: true) == ["system": "system.caf"])
        #expect(RecordingSession.recordedFiles(mic: true, system: true).count == 2)
        #expect(RecordingSession.recordedFiles(mic: false, system: false).isEmpty)
        #expect(RecordingSession.captureProblems(
            expectsFarEnd: true, micHeard: false, farEnd: nil, systemFailed: true) == ["far_end_not_recorded"])
    }

    @Test("An unanswered microphone prompt raises the missing-permission warning")
    func unansweredPrompt() async {
        let calls = Counter()
        let result = await RecordingSession.startMicrophone(
            status: .notDetermined,
            requestAccess: { try? await Task.sleep(for: .seconds(2)); return false },
            timeout: 0.1, start: { calls.bump() }, late: { _ in })
        #expect(result == .denied)
        #expect(RecordingSession.describe(result) == "denied")
        #expect(calls.count == 0)
    }

    @Test("Setup, auto and manual starts share one prompt per grant, including a refusal")
    @MainActor
    func onePromptPerGrant() async {
        let mic = SetupPermissions.Prompt()
        let calendar = SetupPermissions.Prompt()
        let calls = Counter()
        async let first = mic.ask { calls.bump(); return false }
        async let second = mic.ask { calls.bump(); return false }
        let answers = await [first, second]
        #expect(answers == [false, false])
        let retry = await mic.ask { calls.bump(); return true }
        let other = await calendar.ask { calls.bump(); return true }
        #expect(!retry && other)
        #expect(calls.count == 2)
    }

    @Test("A started driver with no written buffers gets only the remainder of the deadline")
    func headerIsNotATrack() {
        #expect(CaptureStart.waiting(audioWritten: false, driverStarted: true, expired: false))
        #expect(!CaptureStart.waiting(audioWritten: false, driverStarted: true, expired: true))
        #expect(!CaptureStart.waiting(audioWritten: true, driverStarted: true, expired: false))
        #expect(!CaptureStart.waiting(audioWritten: false, driverStarted: false, expired: false))
    }

    @Test("A busy start lock waits for setup to finish, but only until the deadline")
    func busyStartLock() async {
        let acquired = await CaptureStart.blocking {
            let lock = NSLock()
            let held = DispatchSemaphore(value: 0)
            let release = DispatchSemaphore(value: 0)
            Thread.detachNewThread {
                lock.lock()
                held.signal()
                _ = release.wait(timeout: .now() + 5)
                lock.unlock()
            }
            defer { release.signal() }
            guard held.wait(timeout: .now() + 2) == .success else { return false }
            if (try? CaptureStart.acquire(lock, timeout: 0.05)) != nil {
                lock.unlock()
                return false
            }
            // Its own thread: the shared queue can be starved for seconds by the other tests.
            Thread.detachNewThread { Thread.sleep(forTimeInterval: 0.05); release.signal() }
            do {
                try CaptureStart.acquire(lock, timeout: 2)
                lock.unlock()
                return true
            } catch { return false }
        }
        #expect(acquired)
    }

    @Test("A late tap joins the session and clears the far-end warning")
    @MainActor
    func lateSystemStart() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root)
        defer { session.stop() }
        let release = DispatchSemaphore(value: 0)
        _ = await session.start(timeout: 0.1, status: { .denied }) { tap in
            _ = release.wait(timeout: .now() + 5)
            guard !tap.isSealed else { throw CancellationError() }
        }
        #expect(!session.systemRunning)
        var warnings: [SystemAudioRecorder.FarEndProblem?] = []
        session.onFarEndProblem = { warnings.append($0) }
        session.noticeFarEndProblem(now: Date())
        #expect(warnings == [.neverHeard])
        release.signal()
        for _ in 0..<100 where !session.systemRunning { try? await Task.sleep(for: .milliseconds(20)) }
        #expect(session.systemRunning)
        #expect(warnings == [.neverHeard, nil])
    }

    @Test("Stop, doctor and permissions answer before and after the start deadline", arguments: [false, true])
    @MainActor
    func stopDuringStart(afterTimeout: Bool) async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root)
        try Data(count: 4096).write(to: session.dir.appendingPathComponent("system.caf"))
        let entered = AsyncStream<Void>.makeStream()
        let release = DispatchSemaphore(value: 0)
        defer { release.signal() }
        let returned = Counter()
        let pending = Task { @MainActor in
            await session.start(timeout: 0.2, status: { .denied }) { tap in
                entered.continuation.yield(())
                entered.continuation.finish()
                _ = release.wait(timeout: .now() + 5)
                if tap.isSealed { returned.bump() }
            }
        }
        for await _ in entered.stream { break }
        if afterTimeout { _ = await pending.value }
        guard case .warn = DoctorReport.checkLiveRecording(root).status else {
            Issue.record("doctor missed the in-progress manifest")
            return
        }
        #expect(PermissionsCommand.report(microphone: .notAsked, heardAt: nil, now: Date())
            == ["microphone": "unknown", "call_audio": "unknown"])
        var acknowledged = false
        RecordRequest.handle("R stop", live: nil, reply: { id, answer in
            acknowledged = id == "R" && answer == .done
        }, act: { action in
            #expect(acknowledged && action == .stop)
            #expect(!session.stop())
        })
        #expect(!FileManager.default.fileExists(atPath: session.dir.path))
        #expect(await pending.value == .denied)
        #expect(returned.count == 0)
        release.signal()
        for _ in 0..<100 where returned.count == 0 { try? await Task.sleep(for: .milliseconds(20)) }
        #expect(returned.count == 1)
        #expect(!session.systemRunning && !session.hasAudio)
        #expect(RecordingSession.inProgress(root: root).isEmpty)
    }

    @Test("A tap that returns without writing audio cannot leave an empty recording")
    @MainActor
    func noBuffers() async throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root)
        let url = session.dir.appendingPathComponent("system.caf")
        let mic = await session.start(timeout: 0.1, status: { .denied }) { _ in
            try Data(count: 4096).write(to: url)
        }
        #expect(mic == .denied)
        #expect(!session.hasAudio)
        #expect(!session.stop(reason: "start-failed"))
        #expect(!FileManager.default.fileExists(atPath: session.dir.path))
    }
}
