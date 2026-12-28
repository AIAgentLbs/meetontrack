import Foundation

enum CaptureRecoveryPolicy {
    static let silenceAttemptLimit = 3

    // MEETONTRACK-280: only delivery from the current device ends backoff.
    struct Stall {
        var outputClock = false
        var startedAt = Date()
        private var retry: TimeInterval = 0

        func isDue(now: Date, lastBufferAt: Date?) -> Bool {
            let threshold: TimeInterval = outputClock ? 3 : 20
            if let lastBufferAt { return now.timeIntervalSince(lastBufferAt) >= threshold }
            return now.timeIntervalSince(startedAt) >= max(threshold, retry)
        }

        mutating func rebuilt(at now: Date, hadBuffers: Bool) {
            startedAt = now
            retry = hadBuffers ? 3 : min(20, max(3, retry * 2))
        }
    }

    static func shouldRecover(
        now: Date, firstBufferAt: Date?, lastAudibleAt: Date?,
        outputChanged: Bool, callHasOutput: Bool, lastRecoveryAt: Date?, attempts: Int
    ) -> Bool {
        guard let firstBufferAt,
              lastRecoveryAt.map({ now.timeIntervalSince($0) >= 20 }) ?? true else { return false }
        if outputChanged { return true }
        // Quiet alone is ambiguous — the far end may simply be silent — so it
        // alone spends the attempt budget. A tap that never carried sound
        // counts from its first buffer.
        return attempts < silenceAttemptLimit && callHasOutput
            && now.timeIntervalSince(lastAudibleAt ?? firstBufferAt) >= 20
    }
}
