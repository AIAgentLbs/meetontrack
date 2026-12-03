import Testing
@testable import meetingcopilot

struct SystemTapPolicyTests {
    @Test func theTapIsTheLastStreamWithItsChannelCount() {
        // Speakers with no inputs: the tap is the only stream.
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [2], tapChannels: 2, interleaved: true) == 0..<1)
        // A headset's mono mic comes first, then the interleaved stereo tap.
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [1, 2], tapChannels: 2, interleaved: true) == 1..<2)
        // A stereo input ahead of the tap: still the last one.
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [2, 2], tapChannels: 2, interleaved: true) == 1..<2)
        // Non-interleaved stereo tap after a mono mic: the last two buffers.
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [1, 1, 1], tapChannels: 2, interleaved: false) == 1..<3)
        // Nothing that fits is skipped, never misread.
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [1], tapChannels: 2, interleaved: true) == nil)
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [], tapChannels: 2, interleaved: true) == nil)
        #expect(SystemTapPolicy.tapBuffers(channelsPerBuffer: [2], tapChannels: 0, interleaved: true) == nil)
    }

    @Test func buffersAreLabelledWithTheDevicesRealRate() {
        #expect(SystemTapPolicy.deliveredRate(tapRate: 48_000, deviceRate: 16_000) == 16_000)
        #expect(SystemTapPolicy.deliveredRate(tapRate: 48_000, deviceRate: nil) == 48_000)
        #expect(SystemTapPolicy.deliveredRate(tapRate: 48_000, deviceRate: 0) == 48_000)
    }

    @Test func aSilentAppTapWidensToTheWholeSystemOnlyAfterRebuildsFail() {
        #expect(!SystemTapPolicy.shouldWidenToEverything(scopeIsApps: true, attempts: 1, callHasOutput: true))
        #expect(SystemTapPolicy.shouldWidenToEverything(scopeIsApps: true, attempts: 2, callHasOutput: true))
        // The call app stopped playing: a quiet call, not a lost tap.
        #expect(!SystemTapPolicy.shouldWidenToEverything(scopeIsApps: true, attempts: 3, callHasOutput: false))
        #expect(!SystemTapPolicy.shouldWidenToEverything(scopeIsApps: false, attempts: 5, callHasOutput: true))
    }
}
