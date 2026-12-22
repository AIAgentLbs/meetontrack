import Foundation
import Testing
@testable import meetingcopilot

struct SystemCaptureHealthTests {
    @Test func lostCaptureAndRouteChangesRecoverButNaturalSilenceDoesNotLoop() {
        let now = Date(timeIntervalSince1970: 1000)
        func decision(audible: Double? = 25,
                      route: Bool = false, playing: Bool = true,
                      retry: Double? = nil, attempts: Int = 0) -> Bool {
            CaptureRecoveryPolicy.shouldRecover(
                now: now, firstBufferAt: now.addingTimeInterval(-100),
                lastAudibleAt: audible.map { now.addingTimeInterval(-$0) },
                outputChanged: route, callHasOutput: playing,
                lastRecoveryAt: retry.map { now.addingTimeInterval(-$0) }, attempts: attempts
            )
        }
        #expect(decision())
        #expect(decision(audible: 10, route: true))
        #expect(decision(audible: nil))
        #expect(!decision(playing: false))
        #expect(!decision(audible: 10))
        #expect(!decision(retry: 10))
        #expect(!decision(attempts: 3))
        #expect(decision(route: true, attempts: 3))
    }

    @Test func onlyMissingDeliveryIsAStall() {
        let start = Date(timeIntervalSince1970: 1000)
        var stall = CaptureRecoveryPolicy.Stall()
        stall.startedAt = start
        stall.outputClock = true
        #expect(!stall.isDue(now: start.addingTimeInterval(2.99), lastBufferAt: start))
        #expect(stall.isDue(now: start.addingTimeInterval(3), lastBufferAt: start))
        #expect(stall.isDue(now: start.addingTimeInterval(3), lastBufferAt: nil))
        // Silent and muted buffers both advance the delivery timestamp.
        let now = start.addingTimeInterval(100)
        #expect(!stall.isDue(now: now, lastBufferAt: now))
        stall.outputClock = false
        #expect(!stall.isDue(now: start.addingTimeInterval(3), lastBufferAt: start))
        #expect(!stall.isDue(now: start.addingTimeInterval(19), lastBufferAt: start))
        #expect(stall.isDue(now: start.addingTimeInterval(20), lastBufferAt: start))
    }

    @Test func noFirstBufferBacksOffUntilDeliveryResumes() {
        var stall = CaptureRecoveryPolicy.Stall()
        stall.outputClock = true
        var now = Date(timeIntervalSince1970: 1000)
        stall.rebuilt(at: now, hadBuffers: true)
        for delay: TimeInterval in [3, 6, 12, 20, 20] {
            #expect(!stall.isDue(now: now.addingTimeInterval(delay - 0.1), lastBufferAt: nil))
            now = now.addingTimeInterval(delay)
            #expect(stall.isDue(now: now, lastBufferAt: nil))
            stall.rebuilt(at: now, hadBuffers: false)
        }
        let delivered = now.addingTimeInterval(1)
        now = delivered.addingTimeInterval(3)
        #expect(stall.isDue(now: now, lastBufferAt: delivered))
        stall.rebuilt(at: now, hadBuffers: true)
        #expect(stall.isDue(now: now.addingTimeInterval(3), lastBufferAt: nil))
    }

    @Test func longGapsUseTheWholeFileRateWithoutA32BitLimit() {
        #expect(MicRecorder.silenceFrames(gap: 125.5, sampleRate: 96_000) == 12_048_000)
        #expect(MicRecorder.silenceFrames(gap: 50_000, sampleRate: 96_000) == 4_800_000_000)
    }

    /// The 2026-10-21 call: the tap kept delivering a −92 dBFS floor, which
    /// the old nonzero test (1e-5) counted as working capture for 39 minutes.
    @Test func faintFloorIsNotAudible() {
        #expect(Float(2.5e-5) < AudioLevel.audibleFloor)
        #expect(AudioLevel.audibleFloor < AudioLevel.speechThreshold)
    }
}
