import Foundation
import Testing
@testable import meetingcopilot

struct CallWindowRecordingTests {
    typealias Node = CallWindow.Node
    private let start = Date(timeIntervalSince1970: 1000)

    private func zoom(_ visible: [String], active: [String]) -> CallWindow {
        CallWindow.parse(.zoom, Node("AXWindow", children: visible.map { name in
            Node("AXTabGroup", name + ", Computer audio unmuted" + (active.contains(name) ? ", Active speaker" : ""))
        }))
    }

    @Test func delayAndCoverage() {
        var timeline = CallSpeakers()
        let names = ["Uma Pine", "Ira Moss", "Лия Мирная"]
        timeline.record(zoom(names, active: ["Uma Pine"]), at: 1_750)
        timeline.record(zoom(names, active: ["Ira Moss"]), at: 2_750)
        timeline.record(nil, at: 3_750)
        func name(_ start: Int, _ end: Int?) -> String? {
            CallSpeakers.name(in: timeline.turns, start: start, end: end)
        }
        #expect(name(999, nil) == nil)
        #expect(name(1_000, 1_200) == "Uma Pine")
        #expect(name(1_000, 3_000) == nil)
        #expect(name(1_500, 3_000) == "Ira Moss")
        #expect(name(2_000, nil) == "Ira Moss")
        #expect(name(3_000, nil) == nil)
        timeline.record(zoom(names, active: ["Лия Мирная"]), at: 5_750)
        #expect(name(6_999, nil) == "Лия Мирная")
        #expect(name(7_000, nil) == nil)
    }

    @Test func ownerOverlapAndShrinkingStage() {
        var timeline = CallSpeakers(owners: ["uma  pine"])
        let names = ["Uma Pine", "Ira Moss", "Лия Мирная"]
        timeline.record(zoom(names, active: ["Uma Pine"]), at: 750)
        timeline.record(zoom(names, active: ["Ira Moss", "Лия Мирная"]), at: 1_750)
        timeline.record(zoom(Array(names.prefix(2)), active: []), at: 2_750)
        #expect(timeline.turns.isEmpty)
        timeline.record(zoom(Array(names.prefix(2)), active: []), at: 62_750)
        #expect(timeline.turns.last?.name == "Ira Moss")
    }

    @Test func unusableParticipantBlocksFallbackAndAmbiguousSpeech() {
        var timeline = CallSpeakers(owners: ["Uma Pine"])
        let names = ["Uma Pine", "Ira Moss", "Rye 2"]
        timeline.record(zoom(names, active: []), at: 750)
        timeline.record(zoom(names, active: ["Rye 2", "Ira Moss"]), at: 1_750)
        timeline.record(zoom(Array(names.prefix(2)), active: []), at: 2_750)
        #expect(timeline.turns.isEmpty)
        timeline.record(zoom(names, active: ["Ira Moss"]), at: 3_750)
        #expect(timeline.turns.last?.name == "Ira Moss")
    }

    @Test func teamsSingleOpenMicNeedsTheWholeStage() {
        func stage(_ muted: [String]) -> CallWindow {
            let tiles = muted.map { Node("AXMenuItem", "\($0), Muted, Has context menu") }
            return CallWindow.parse(.teams, Node("AXWindow", children: tiles + [
                Node("AXButton", id: "hangup-button"),
                Node("AXMenuItem", "Uma Pine, Unmuted, Has context menu"),
            ]))
        }
        #expect(stage(["Ira Moss", "Rye 2"]).speaking.isEmpty)
        var timeline = CallSpeakers()
        timeline.record(stage(["Ira Moss", "Лия Мирная"]), at: 750)
        timeline.record(stage(["Ira Moss"]), at: 1_750)
        #expect(CallSpeakers.name(in: timeline.turns, start: 0, end: 1000) == "Uma Pine")
        #expect(CallSpeakers.name(in: timeline.turns, start: 1000, end: 2000) == nil)
    }

    @Test @MainActor func switchDefaultsOffAndIsAbsentFromSetup() throws {
        let path = ["speaker_names", "call_window"]
        let entry = try #require(SettingsSchema.sections.flatMap(\.entries).first { $0.path == path })
        #expect(!entry.askedInSetup)
        #expect(entry.defaultValue as? Bool == false)
        #expect(!Config.readCallWindow(in: nil))
        #expect(!Config.readCallWindow(in: ["speaker_names": ["enabled": true]]))
        #expect(!Config.readCallWindow(in: ["speaker_names": ["call_window": "yes"]]))
        #expect(Config.readCallWindow(in: ["speaker_names": ["call_window": true]]))
        let monitor = CallWindowMonitor()
        monitor.update(families: ["us.zoom.xos"], enabled: true)
        #expect(!monitor.isReading)
        monitor.begin(families: ["us.zoom.xos"], enabled: Config.readCallWindow(in: [:]))
        #expect(!monitor.isReading)
        #expect(monitor.speakers.turns.isEmpty)
    }

    @Test func windowSelection() {
        #expect(CallWindowReader.service(bundle: "us.zoom.xos", title: "Home", id: "") == nil)
        #expect(CallWindowReader.service(bundle: "us.zoom.xos", title: "", id: "zm.meeting.main") == .zoom)
        #expect(CallWindowReader.service(bundle: "com.google.Chrome", title: "Inbox", id: "") == nil)
        #expect(CallWindowReader.service(bundle: "com.google.Chrome", title: "Meet - abc-defg-hij", id: "") == .meet)
        #expect(CallWindowReader.service(bundle: "com.google.Chrome", title: "Sync | Microsoft Teams", id: "") == .teams)
    }

    @Test func movedTabReopensDiscoveryOnlyWhenOldWindowIsGone() {
        let list = ["Inbox", "Meet - abc-defg-hij"]
        let hidden = CallWindowReader.windowsToRead(list, matches: { $0 == "Old" }, stillAlive: { true })
        #expect(hidden == nil)
        let moved = CallWindowReader.windowsToRead(list, matches: { $0 == "Old" }, stillAlive: { false })
        #expect(moved?.bound == false)
        #expect(moved?.windows == list)
        let bound = CallWindowReader.windowsToRead(list, matches: { $0 == list[1] }, stillAlive: { true })
        #expect(bound?.bound == true)
        #expect(bound?.windows == [list[1]])
    }

    @Test @MainActor func disablingClearsTurnsAndReenablingStartsEmpty() throws {
        let monitor = CallWindowMonitor()
        let apps = ["test.Browser"]
        monitor.begin(families: apps, enabled: true)
        defer { monitor.stop() }
        let now = Date()
        monitor.observe(.init(presence: .seen, reading: zoom(["Ira Moss"], active: ["Ira Moss"])), at: now)
        monitor.update(families: apps, enabled: true, paused: true)
        #expect(monitor.speakers.turns.count == 1)
        monitor.update(families: apps, enabled: false)
        #expect(monitor.speakers.turns.isEmpty)
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        try monitor.save(to: dir, audioStart: now)
        #expect(SpeakerNames.read(from: dir) == nil)
        monitor.update(families: apps, enabled: true)
        monitor.observe(.init(presence: .seen, reading: zoom(["Uma Pine"], active: ["Uma Pine"])), at: now.addingTimeInterval(5))
        #expect(monitor.speakers.turns.map(\.name) == ["Uma Pine"])
    }

    @Test func treeRequestsRestoreOnlyOurChanges() {
        var requests = CallTreeRequests()
        var writes: [String] = []
        func ask(_ id: String, manual: Bool?, enhanced: Bool? = nil, app: String? = nil, success: Bool = true) {
            requests.ask(id as NSString, app: app.map { $0 as NSString }, read: { key in
                key == CallTreeRequests.manual ? manual : enhanced
            }, set: { key, enabled in
                writes.append("\(id) \(key) \(enabled)")
                return success && (enabled || id != "closed")
            })
        }
        ask("app", manual: false, enhanced: false)
        ask("app", manual: false, enhanced: false)
        ask("closed", manual: false, app: "app")
        ask("window", manual: false, app: "app")
        ask("window", manual: false, app: "app")
        ask("other", manual: true, enhanced: false)
        ask("reader", manual: false, enhanced: true)
        ask("reader window", manual: nil, app: "reader")
        ask("other window", manual: nil, app: "other")
        ask("unknown", manual: nil)
        ask("on", manual: true, app: "app")
        ask("unreadable", manual: nil, enhanced: false, app: "app")
        ask("failed", manual: false, app: "app", success: false)
        ask("failed", manual: false, app: "app")
        ask("browser", manual: nil, enhanced: false)
        requests.reset()
        requests.reset()
        #expect(writes == [
            "app AXManualAccessibility true", "app AXEnhancedUserInterface true",
            "closed AXManualAccessibility true", "window AXManualAccessibility true",
            "unknown AXManualAccessibility true", "unreadable AXManualAccessibility true",
            "failed AXManualAccessibility true", "failed AXManualAccessibility true",
            "browser AXManualAccessibility true", "browser AXEnhancedUserInterface true",
            "app AXManualAccessibility false", "app AXEnhancedUserInterface false",
            "closed AXManualAccessibility false", "window AXManualAccessibility false",
            "unknown AXManualAccessibility false", "unreadable AXManualAccessibility false",
            "failed AXManualAccessibility false",
            "browser AXManualAccessibility false", "browser AXEnhancedUserInterface false",
        ])
        writes.removeAll()
        ask("app", manual: false)
        requests.reset()
        #expect(writes.last == "app AXManualAccessibility false")
    }

    @Test(arguments: [CallWindowReader.Presence.seen, .minimized, .hidden, .outOfSight, .noPermission, .unreadable])
    func windowAbsenceNeedsContinuousProof(_ interruption: CallWindowReader.Presence) {
        var end = CallWindowEnd()
        for i in 0...10 { end.observe(.missing, at: start.addingTimeInterval(Double(i))) }
        #expect(!end.ended(at: start.addingTimeInterval(10)))
        end.observe(.seen, at: start.addingTimeInterval(11))
        for i in 12...19 { end.observe(.missing, at: start.addingTimeInterval(Double(i))) }
        #expect(!end.ended(at: start.addingTimeInterval(19)))
        end.observe(interruption, at: start.addingTimeInterval(20))
        for i in 21...28 { end.observe(.missing, at: start.addingTimeInterval(Double(i))) }
        #expect(!end.ended(at: start.addingTimeInterval(28)))
        end.observe(.missing, at: start.addingTimeInterval(29))
        #expect(end.ended(at: start.addingTimeInterval(29)))
        #expect(!end.ended(at: start.addingTimeInterval(35)))
        end.observe(.missing, at: start.addingTimeInterval(35))
        #expect(!end.ended(at: start.addingTimeInterval(35)))
    }

    @Test(arguments: [RecordingSession.Trigger.micActivity, .calendar, .manual])
    @MainActor func controllerUsesCountdownEvenWithMicHeld(_ trigger: RecordingSession.Trigger) throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: root) }
        let session = try RecordingSession(root: root, trigger: trigger)
        let settings = Config.AutoRecordSettings()
        var clock = session.startedAt
        let controller = AutoRecordController(settings: settings, calendar: nil, loadSettings: { settings },
            checkMic: { _ in .init(active: true, names: [], families: [], allHolders: []) },
            now: { clock }, skips: { [] })
        var stops: [String] = []
        controller.currentSession = { session }
        controller.stopRecording = { reason, _ in stops.append(reason) }
        session.callWindow.end.observe(.seen, at: clock)
        for _ in 0...8 {
            clock.addTimeInterval(1)
            session.callWindow.end.observe(.missing, at: clock)
        }
        controller.tick()
        #expect((controller.countdown.pending != nil) == (trigger != .manual))
        #expect(stops.isEmpty)
        session.noteLiveMicSpeech("Hello", now: clock)
        controller.tick()
        #expect(controller.countdown.pending == nil)
        for _ in 0..<8 {
            clock.addTimeInterval(1)
            session.callWindow.end.observe(.missing, at: clock)
        }
        controller.tick()
        for _ in 0..<120 {
            clock.addTimeInterval(1)
            session.callWindow.end.observe(.missing, at: clock)
        }
        controller.tick()
        #expect(stops == (trigger == .manual ? [] : ["call-window-closed"]))
    }

    @Test func missingWindowRequiresQuietOnBothSides() {
        var end = CallWindowEnd()
        end.observe(.seen, at: start)
        for i in 1...9 { end.observe(.missing, at: start.addingTimeInterval(Double(i))) }
        let now = start.addingTimeInterval(9)
        #expect(end.ended(at: now))
        #expect(!end.ended(at: now, lastSystemSoundAt: now.addingTimeInterval(-1)))
        #expect(!end.ended(at: now, lastMicSpeechAt: now))
    }

    @Test func retranscriptionResolvesSavedTurnsAgainstNewTimings() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        var names = SpeakerNames()
        names.pendingTurns = [.init(start: 0, end: 1000, name: "Ira Moss")]
        try names.write(to: dir)
        let first = Transcript(engine: "test", model: "test", created_at: "", segments: [
            .init(speaker: "them", start_ms: 0, end_ms: 900, text: "Hello"),
        ])
        try first.write(to: dir)
        let stored = try #require(SpeakerNames.read(from: dir))
        #expect(stored.callWindowLines == ["them:0:900": "Ira Moss"])
        try stored.merged(with: SpeakerNames(speakers: [
            "them A": .init(name: "Uma Pine", source: .model, confidence: "high"),
        ])).write(to: dir)
        PostProcessor.rename("them", to: "Linn Vale", in: dir)
        PostProcessor.markForRetranscription(dir)
        let reset = try #require(SpeakerNames.read(from: dir))
        #expect(reset.windowOnly == true)
        #expect(reset.speakers.isEmpty)
        #expect(reset.callWindowLines == nil)
        #expect(PostProcessor.readTranscript(dir) == nil)
        let next = Transcript(engine: "test", model: "test", created_at: "", segments: [
            .init(speaker: "them A", start_ms: 100, end_ms: 800, text: "Hello"),
            .init(speaker: "them", start_ms: 1100, end_ms: 1500, text: "Later"),
        ])
        try next.write(to: dir)
        let resolved = try #require(SpeakerNames.read(from: dir))
        #expect(resolved.callWindowLines == ["them A:100:800": "Ira Moss"])
        #expect(resolved.pendingTurns?.first?.name == "Ira Moss")
    }

    @Test func failedRetranscriptionKeepsNames() throws {
        let fm = FileManager.default
        let dir = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try fm.createDirectory(at: dir, withIntermediateDirectories: true)
        let transcript = dir.appendingPathComponent("transcript.json")
        defer {
            try? fm.setAttributes([.immutable: false], ofItemAtPath: transcript.path)
            try? fm.removeItem(at: dir)
        }
        try SpeakerNames(speakers: ["them": .init(name: "Linn Vale", source: .manual)]).write(to: dir)
        try Data("{}".utf8).write(to: transcript)
        try fm.setAttributes([.immutable: true], ofItemAtPath: transcript.path)
        #expect(!PostProcessor.markForRetranscription(dir))
        #expect(SpeakerNames.read(from: dir)?.speakers["them"]?.name == "Linn Vale")
        try fm.setAttributes([.immutable: false], ofItemAtPath: transcript.path)
        // A damaged names file must not block a new transcription.
        try Data("broken".utf8).write(to: dir.appendingPathComponent(SpeakerNames.file))
        #expect(PostProcessor.markForRetranscription(dir))
        #expect(!fm.fileExists(atPath: transcript.path))
    }

    @Test func liveAndSavedTurnsRespectCorrections() async throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: dir) }
        let turns = [CallSpeakers.Turn(start: 0, end: 1000, name: "Ira Moss"),
                     CallSpeakers.Turn(start: 1000, end: 2000, name: "Uma Pine")]
        let live = LiveTranscriptionCoordinator.Snapshot(isRecording: true, isEnabled: true, entries: [
            .speech(.init(speaker: .you, text: "Hello", startMilliseconds: 10, isProvisional: false)),
            .speech(.init(speaker: .them, text: "Hi", startMilliseconds: 200, isProvisional: true)),
        ], status: .live, windowTurns: turns)
        let path = dir.appendingPathComponent("live.json")
        let exporter = LiveTranscriptExporter(destination: path)
        for calendar in [nil, "Confirmed"] as [String?] {
            await exporter.publish(live, context: .init(meetingID: "test", title: "Test", startedAt: start,
                remoteAttendees: [], meetingLink: nil, oneToOneRemoteSpeaker: calendar))
            let json = try #require(JSONSerialization.jsonObject(with: Data(contentsOf: path)) as? [String: Any])
            let lines = try #require(json["segments"] as? [[String: Any]])
            #expect(lines[0]["speaker"] == nil)
            #expect(lines[1]["speaker"] as? String == (calendar ?? "Ira Moss"))
            #expect(lines[1]["speaker_confidence"] as? String == (calendar == nil ? "call-window" : "calendar-one-on-one"))
        }

        let transcript = Transcript(engine: "test", model: "test", created_at: "", segments: [
            .init(speaker: "me", start_ms: 0, end_ms: 100, text: "Hello"),
            .init(speaker: "them", start_ms: 200, end_ms: 800, text: "Hi"),
            .init(speaker: "them", start_ms: 1200, end_ms: 1800, text: "Bye"),
            .init(speaker: "them A", start_ms: 2200, end_ms: 2800, text: "Later"),
        ])
        var names = SpeakerNames()
        names.pendingTurns = turns
        try names.write(to: dir)
        try transcript.write(to: dir)
        let stored = try #require(SpeakerNames.read(from: dir))
        #expect(stored.pendingTurns?.map(\.name) == turns.map(\.name))
        #expect(stored.callWindowLines == ["them:200:800": "Ira Moss", "them:1200:1800": "Uma Pine"])
        #expect(PostProcessor.outstanding(dir, policy: .init(names: true, summary: false)).names)
        #expect(stored.merged(with: SpeakerNames()).windowOnly != true)
        let ai = SpeakerNames(speakers: ["them A": .init(name: "Fallback", source: .model, confidence: "high")])
        let merged = stored.merged(with: ai)
        #expect(merged.displayName(for: transcript.segments[1]) == "Ira Moss")
        #expect(merged.displayName(for: transcript.segments[3]) == "Fallback")
        #expect(transcript.named(with: merged).segments.map(\.speaker) == ["me", "Ira Moss", "Uma Pine", "Fallback"])
        let raw = try String(contentsOf: dir.appendingPathComponent("transcript.json"), encoding: .utf8)
        #expect(!raw.contains("Ira Moss"))
        PostProcessor.rename("them", to: "Typed", in: dir)
        let markdown = try String(contentsOf: dir.appendingPathComponent("transcript.md"), encoding: .utf8)
        #expect(markdown.contains("Typed"))
        #expect(!markdown.contains("Ira Moss"))
        #expect(!markdown.contains("Uma Pine"))
        var confirmed = SpeakerNames(speakers: ["them": .init(name: "Prior", source: .model, confidence: "high")])
        confirmed.pendingTurns = turns
        confirmed.resolveTurns(in: transcript)
        #expect(confirmed.displayName(for: transcript.segments[1]) == "Prior")
        #expect(confirmed.callWindowLines?.isEmpty == true)
        var cleared = stored
        cleared.speakers["them"] = .init(name: nil, source: .manual)
        #expect(cleared.merged(with: ai).displayName(for: transcript.segments[1]) == nil)
    }
}
