import Foundation

/// The decisions behind the far-end tap, kept free of Core Audio so they can
/// be tested (MEETONTRACK-89, 209, 210). The setup follows a recorder that
/// keeps Chrome, Zoom and Meet calls audible: Yogurt's yogurt-audio (MIT,
/// Frigade; see THIRD-PARTY-NOTICES.md).
enum SystemTapPolicy {
    /// Which buffers of the aggregate device's input carry the tap.
    ///
    /// An aggregate clocked by the speakers also lists that device's own
    /// inputs (a headset's mic) ahead of the tap's stream, so the tap is the
    /// last stream with its channel count: one buffer when interleaved or
    /// mono, one buffer per channel otherwise. nil when no such stream is
    /// there — the buffer is skipped rather than read as the wrong audio.
    static func tapBuffers(channelsPerBuffer: [UInt32], tapChannels: UInt32, interleaved: Bool) -> Range<Int>? {
        guard tapChannels > 0 else { return nil }
        if interleaved || tapChannels == 1 {
            guard let last = channelsPerBuffer.lastIndex(of: tapChannels) else { return nil }
            return last..<(last + 1)
        }
        let count = Int(tapChannels)
        guard channelsPerBuffer.count >= count,
              channelsPerBuffer.suffix(count).allSatisfy({ $0 == 1 }) else { return nil }
        return (channelsPerBuffer.count - count)..<channelsPerBuffer.count
    }

    /// The rate the buffers really arrive at. The aggregate runs at its clock
    /// device's nominal rate; a Bluetooth headset with its mic on drops the
    /// output to 16 kHz while the tap still reports 48 kHz, and labelled 48 kHz
    /// the far end would be written at three times its speed.
    static func deliveredRate(tapRate: Double, deviceRate: Double?) -> Double {
        guard let deviceRate, deviceRate > 0 else { return tapRate }
        return deviceRate
    }

    /// After this many rebuilds of a tap on the call app's processes with no
    /// sound coming back while the app plays, record the whole system instead:
    /// a notification chime in the transcript is a small wrong, a silent far
    /// end for the rest of the call is the one this program exists to avoid.
    static let widenAfterAttempts = 2

    static func shouldWidenToEverything(scopeIsApps: Bool, attempts: Int, callHasOutput: Bool) -> Bool {
        scopeIsApps && callHasOutput && attempts >= widenAfterAttempts
    }
}
