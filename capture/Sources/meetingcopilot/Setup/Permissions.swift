import AVFoundation
import AppKit
import EventKit
import Foundation

/// Asking macOS for what meetingcopilot needs, from inside the app rather than from a
/// terminal.
///
/// Where the asking happens is not a detail. macOS attributes a grant to the
/// process that asked for it, so a wizard run from a shell teaches the system
/// that *Terminal* may record — and meetingcopilot, started by launchd, then records a
/// full-length silent file with nothing to show for it (.issues/rca-002).
/// Setup and recording share the same requests in the running app.
@MainActor
enum SetupPermissions {
    /// What we can say about one permission. `unknown` is not laziness: for
    /// system audio there is no API that reads the answer, and pretending
    /// otherwise would be the more comfortable lie.
    enum State: Equatable {
        case granted
        case denied
        case notAsked
        case unknown
    }

    /// Share a pending prompt with setup and reuse its answer if TCC still says notDetermined.
    @MainActor
    final class Prompt {
        private var request: Task<Bool, Never>?
        var requested: Bool { request != nil }

        func ask(_ prompt: @escaping @Sendable () async -> Bool) async -> Bool {
            if let request { return await request.value }
            let task = Task.detached { await prompt() }
            request = task
            return await task.value
        }
    }

    private static let micPrompt = Prompt()
    private static let calendarPrompt = Prompt()

    // MARK: - microphone

    nonisolated static func microphone() -> State {
        ThisTurn.answer("microphone") {
            switch AVCaptureDevice.authorizationStatus(for: .audio) {
            case .authorized: return State.granted
            case .notDetermined: return State.notAsked
            default: return State.denied
            }
        }
    }

    /// Raises the system prompt when nothing has been decided yet, and returns
    /// the answer. On a decided permission it returns what was decided without
    /// prompting — macOS wouldn't prompt again anyway.
    static func requestMicrophone() async -> State {
        let state = await CaptureStart.blocking { microphone() }
        guard state == .notAsked else { return state }
        let granted = await micPrompt.ask { await AVCaptureDevice.requestAccess(for: .audio) }
        ThisTurn.forget()
        return granted ? .granted : .denied
    }

    // MARK: - calendar

    nonisolated static func calendar() -> State {
        ThisTurn.answer("calendar") {
            switch EKEventStore.authorizationStatus(for: .event) {
            case .fullAccess: return State.granted
            case .notDetermined: return State.notAsked
            default: return State.denied
            }
        }
    }

    /// The answer to the prompt, taken from the prompt itself.
    ///
    /// `authorizationStatus` is not asked again afterwards on purpose: EventKit
    /// answers it from a cache that a grant made in this process does not
    /// update. Measured on 19 August 2026 — tccd logs the request and returns
    /// "allowed", and the same process goes on reporting `notDetermined` until
    /// it is launched again. The request's own answer is the only fresh one
    /// there is, which is what `CalendarWatcher` has always relied on.
    static func requestCalendar(allowPrompt: Bool = true) async -> State {
        let state = await CaptureStart.blocking { calendar() }
        guard state == .notAsked else { return state }
        guard allowPrompt || calendarPrompt.requested else { return state }
        let granted = await calendarPrompt.ask {
            let store = EKEventStore()
            return (try? await store.requestFullAccessToEvents()) ?? false
        }
        return granted ? .granted : .denied
    }

    // MARK: - launch at login

    /// Whether the Start-at-login row still has work in it. The bare binary
    /// used to have to hand itself over to launchd before any grant was worth
    /// asking for; an application is already its own responsible process, so
    /// the only question left is the ordinary one macOS asks of every app.
    static func needsStartAtLogin(loginItem: LoginItem.State) -> Bool {
        switch loginItem {
        case .enabled: return false
        // A bare build can't register anything, and nagging about it in a
        // window someone opened from `swift run` helps nobody.
        case .unavailable: return false
        case .notRegistered, .needsApproval: return true
        }
    }

    static var needsStartAtLogin: Bool {
        needsStartAtLogin(loginItem: LoginItem.status())
    }

    // MARK: - system audio

    /// What a test of the system-audio path found.
    enum SystemAudioResult: Equatable {
        /// A tap was created and it captured the tone we played.
        case heard
        /// A tap was created and captured silence. The interesting failure:
        /// this is what a terminal-launched meetingcopilot records for a whole meeting,
        /// and it is indistinguishable from a quiet room until you play a
        /// sound on purpose — which is what this does.
        case silent
        /// The tap could not be created at all.
        case refused(String)
    }

    /// The setup action stays useful until a deliberate tone has actually
    /// made the round trip. A refused tap is retryable after the user changes
    /// System Settings, just like a tap that captured silence.
    static func needsSystemAudioTest(_ result: SystemAudioResult?) -> Bool {
        result != .heard
    }

    /// How long a heard tone is taken at its word before the window asks for
    /// another one. Long enough that a working Mac is never nagged, short
    /// enough that a grant revoked months ago doesn't go on being believed.
    nonisolated static let systemAudioMemory: TimeInterval = 30 * 24 * 60 * 60

    /// What a remembered test is still worth. A grant that was verified this
    /// month is reported as granted; anything older is treated as unknown and
    /// tested again, because the only evidence this permission ever gives is
    /// a tone that made it back.
    nonisolated static func rememberedSystemAudio(
        heardAt: Date?,
        now: Date = Date(),
        memory: TimeInterval = systemAudioMemory
    ) -> SystemAudioResult? {
        guard let heardAt, now.timeIntervalSince(heardAt) <= memory, heardAt <= now else {
            return nil
        }
        return .heard
    }

    /// Create a process tap, play a short tone through the default output, and
    /// report whether the tap heard it.
    ///
    /// This is the only honest check available. There is no API that reads the
    /// system-audio TCC state, and the failure that costs a meeting is not "the
    /// prompt was declined" — it's a tap that is created, runs, and records
    /// silence. Making a sound and listening for it is the difference between
    /// knowing and assuming.
    ///
    /// Creating the tap is also what raises the one-time system prompt, so the
    /// same button both asks and verifies.
    static func testSystemAudio() async -> SystemAudioResult {
        let recorder = SystemAudioRecorder()
        let result: SystemAudioResult? = await CaptureStart.bounded {
            await CaptureStart.blocking {
                let scratch = FileManager.default.temporaryDirectory
                    .appendingPathComponent("meetingcopilot-tap-test-\(UUID().uuidString).caf")
                defer { try? FileManager.default.removeItem(at: scratch) }
                do {
                    try recorder.start(writingTo: scratch, scope: .everything)
                } catch is CancellationError { return .refused(CaptureStart.noAudio) }
                catch { return .refused(String(describing: error)) }
                if !recorder.isSealed { playTone(for: recorder) }
                recorder.stop()
                return recorder.lastSoundAt == nil ? .silent : .heard
            }
        }
        if result == nil { recorder.seal() }
        if result == .heard { SetupState.rememberSystemAudioHeard() }
        else { SetupState.forgetSystemAudioHeard() }
        return result ?? .refused(CaptureStart.noAudio)
    }

    /// A short, quiet tone through the default output. Quiet because someone
    /// is sitting in front of the machine, short because the tap only needs
    /// one buffer above the noise floor to prove itself.
    nonisolated private static func playTone(for recorder: SystemAudioRecorder, seconds: Double = 0.9, frequency: Double = 440) {
        let engine = AVAudioEngine()
        let player = AVAudioPlayerNode()
        let output = engine.outputNode.inputFormat(forBus: 0)
        guard let format = AVAudioFormat(
            standardFormatWithSampleRate: output.sampleRate, channels: 2
        ) else { return }

        let frames = AVAudioFrameCount(format.sampleRate * seconds)
        guard let buffer = AVAudioPCMBuffer(pcmFormat: format, frameCapacity: frames) else {
            return
        }
        buffer.frameLength = frames
        let fade = Double(frames) * 0.05
        for channel in 0..<Int(format.channelCount) {
            guard let samples = buffer.floatChannelData?[channel] else { continue }
            for frame in 0..<Int(frames) {
                // Faded in and out: an abrupt start and stop is a click, and a
                // click is what people remember about a setup screen.
                let position = Double(frame)
                let envelope = min(1, min(position, Double(frames) - position) / fade)
                samples[frame] = Float(
                    0.15 * envelope * sin(2 * .pi * frequency * position / format.sampleRate)
                )
            }
        }

        engine.attach(player)
        engine.connect(player, to: engine.mainMixerNode, format: format)
        do { try engine.start() } catch { return }
        defer { engine.stop() }

        guard !recorder.isSealed else { return }
        player.scheduleBuffer(buffer, at: nil, options: [], completionHandler: nil)
        player.play()
        // Include the tap's delivery lag without relying on a playback completion callback.
        Thread.sleep(forTimeInterval: seconds + 0.4)
    }

    // MARK: - System Settings

    /// Panes worth being able to send someone to. The identifiers are the ones
    /// System Settings answers to; a wrong one opens the top of the app, which
    /// is unhelpful but harmless.
    enum Pane: String {
        case microphone = "Privacy_Microphone"
        /// "Screen & System Audio Recording" — the pane that contains
        /// "System Audio Recording Only".
        case systemAudio = "Privacy_ScreenCapture"
        case calendar = "Privacy_Calendars"
    }

    static func openSettings(_ pane: Pane) {
        let url = URL(
            string: "x-apple.systempreferences:com.apple.preference.security?\(pane.rawValue)"
        )
        guard let url else { return }
        NSWorkspace.shared.open(url)
    }
}
