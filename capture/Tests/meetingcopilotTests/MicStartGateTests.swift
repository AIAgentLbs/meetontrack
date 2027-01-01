import AVFoundation
import Foundation
import Testing

@testable import meetingcopilot

/// MEETONTRACK-189 review: the microphone now starts on a background thread.
/// A voice-processing route that delivers silence asks to fall back to
/// raw capture; if that request lands before `start` finishes, it was dropped
/// and the microphone stayed silent for the rest of the call.
struct MicStartGateTests {
    @Test("A deferred fallback runs once on the background start thread before handoff")
    @MainActor
    func fallbackDuringStartIsKept() async {
        let gate = MicStartGate()
        let ran = Counter()
        let result = await RecordingSession.startMicrophone(
            status: .authorized, requestAccess: { true }, timeout: 2,
            start: {
                gate.beginStart()
                #expect(gate.deferFallback())
                gate.finishStart {
                    #expect(!Thread.isMainThread)
                    ran.bump()
                }
                #expect(ran.count == 1)
                gate.finishStart { ran.bump() }
            }, late: { _ in })
        #expect(result == .started)
        #expect(ran.count == 1)
    }

    @Test("Silence detected after startup uses the serial engine worker off main")
    @MainActor
    func fallbackAfterStartRunsOnWorker() async {
        let gate = MicStartGate()
        gate.beginStart()
        gate.finishStart { Issue.record("unexpected fallback during startup") }
        let onMain: Bool = await withCheckedContinuation { continuation in
            gate.requestFallback {
                dispatchPrecondition(condition: .onQueue(gate.worker))
                continuation.resume(returning: Thread.isMainThread)
            }
        }
        #expect(!onMain)
    }

    @Test("Outside a start the fallback runs at once, and a failed start forgets it")
    func fallbackOutsideStartRunsNow() {
        let gate = MicStartGate()
        #expect(!gate.deferFallback())
        gate.beginStart()
        #expect(gate.deferFallback())
        gate.abandonStart()
        #expect(!gate.deferFallback())
        gate.beginStart()
        gate.finishStart { Issue.record("abandoned fallback ran") }
    }

    @Test("Racing a fallback against the end of a start never loses it")
    func noLostFallback() async {
        for _ in 0..<500 {
            let gate = MicStartGate()
            gate.beginStart()
            let ran = Counter()
            await withTaskGroup(of: Void.self) { group in
                group.addTask { gate.finishStart { ran.bump() } }
                group.addTask { if !gate.deferFallback() { ran.bump() } }
            }
            #expect(ran.count == 1)
        }
    }
}

private final class Counter: @unchecked Sendable {
    private let lock = NSLock()
    private var value = 0
    var count: Int { lock.lock(); defer { lock.unlock() }; return value }
    func bump() { lock.lock(); value += 1; lock.unlock() }
}
