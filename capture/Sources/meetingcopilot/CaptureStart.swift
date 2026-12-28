import Foundation
import os.lock

/// MEETONTRACK-185. A task group would still wait for a stuck child when leaving its scope.
enum CaptureStart {
    static let timeout: TimeInterval = 10
    static var noAudio: String {
        localised("No audio arrived. Check microphone and system audio access in System Settings.",
                  "Звук не поступает. Проверьте доступ к микрофону и системному звуку в Системных настройках.")
    }

    /// Driver success alone can leave a CAF header. Written silence still counts as audio.
    static func waiting(audioWritten: Bool, driverStarted: Bool, expired: Bool) -> Bool {
        driverStarted && !audioWritten && !expired
    }

    /// Wait on the capture worker for a concurrent start (e.g. the setup tone).
    static func acquire(_ lock: NSLock, timeout: TimeInterval = CaptureStart.timeout) throws {
        guard lock.lock(before: Date(timeIntervalSinceNow: timeout)) else { throw CancellationError() }
    }

    static func bounded<Value: Sendable>(
        timeout: TimeInterval = CaptureStart.timeout,
        late: @escaping @Sendable (Value) -> Void = { _ in },
        _ work: @escaping @Sendable () async -> Value
    ) async -> Value? {
        let finished = OSAllocatedUnfairLock(initialState: false)
        @Sendable func claim() -> Bool {
            finished.withLock { taken in
                guard !taken else { return false }
                taken = true
                return true
            }
        }
        return await withCheckedContinuation { continuation in
            DispatchQueue.global().asyncAfter(deadline: .now() + timeout) {
                if claim() { continuation.resume(returning: nil) }
            }
            Task.detached {
                let value = await work()
                if claim() { continuation.resume(returning: value) }
                else { late(value) }
            }
        }
    }

    /// Keep a blocking audio driver off both the main actor and Swift's cooperative pool.
    static func blocking<Value: Sendable>(_ work: @escaping @Sendable () -> Value) async -> Value {
        await withCheckedContinuation { continuation in
            Thread.detachNewThread { continuation.resume(returning: work()) }
        }
    }
}
