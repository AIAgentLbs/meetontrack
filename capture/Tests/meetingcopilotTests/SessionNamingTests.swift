import Foundation
import Testing

@testable import meetingcopilot

/// Folder names are the index of the whole archive: three weeks later the
/// question is never "what happened at 20:39", it's "where's that call with
/// the client". These tests pin down what ends up in the name.
@MainActor
struct SessionNamingTests {
    private func makeRoot() throws -> URL {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("meetingcopilot-naming-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        return root
    }

    /// The timestamp prefix is load-bearing, not decoration: the transcription
    /// queue orders pending sessions by folder name and expects that to be
    /// chronological.
    private func timestamp(_ name: String) -> String {
        String(name.prefix(15))
    }

    private func mode(_ url: URL) throws -> Int {
        let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        return try #require(attributes[.posixPermissions] as? Int)
    }

    @Test("Title and app both land in the folder name")
    func titleAndApp() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let session = try RecordingSession(
            root: root,
            context: MeetingContext(title: "Integration sync", app: "zoom.us"))
        #expect(session.dir.lastPathComponent.hasSuffix("Integration sync (zoom.us)"))
        #expect(timestamp(session.dir.lastPathComponent).contains("."))
    }

    @Test("With no calendar entry, the app alone names the folder")
    func appOnly() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let session = try RecordingSession(root: root, context: MeetingContext(app: "Telegram"))
        #expect(session.dir.lastPathComponent.hasSuffix(" Telegram"))
    }

    @Test("Knowing nothing still gives a valid, timestamped folder")
    func nothingKnown() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let session = try RecordingSession(root: root)
        #expect(session.dir.lastPathComponent.count == 15, "expected a bare timestamp")
        #expect(FileManager.default.fileExists(atPath: session.dir.path))
        #expect(try mode(session.dir) == 0o700)
    }

    @Test("Only recording folders become private, never the chosen root, files or symlink targets")
    func privateSessions() throws {
        let fm = FileManager.default
        let scratch = try makeRoot()
        defer { try? fm.removeItem(at: scratch) }
        // The temporary path itself may start with the /var symlink.
        let base = URL(fileURLWithPath: LLMBackend.realPath(scratch.path), isDirectory: true)
        let root = base.appendingPathComponent("Recordings")
        let outside = base.appendingPathComponent("Outside")
        try fm.createDirectory(at: root, withIntermediateDirectories: false)
        try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: root.path)
        let finished = try RecordingSession(root: root).dir
        let interrupted = try RecordingSession(root: root).dir
        #expect(try mode(root) == 0o755)
        let unrelated = root.appendingPathComponent("Other")
        let linked = root.appendingPathComponent("Linked marker")
        for dir in [outside, finished, interrupted, unrelated, linked] {
            try fm.createDirectory(at: dir, withIntermediateDirectories: true)
            try fm.setAttributes([.posixPermissions: 0o755], ofItemAtPath: dir.path)
        }
        let meta = finished.appendingPathComponent("meta.json")
        let recording = Data(#"{"files":{"mic":"mic.caf"}}"#.utf8)
        try recording.write(to: meta)
        try recording.write(to: interrupted.appendingPathComponent(".recording.json"))
        try recording.write(to: outside.appendingPathComponent("meta.json"))
        try Data("{}".utf8).write(to: unrelated.appendingPathComponent("meta.json"))
        try fm.createSymbolicLink(at: root.appendingPathComponent("Link"), withDestinationURL: outside)
        try fm.createSymbolicLink(at: linked.appendingPathComponent("meta.json"), withDestinationURL: meta)
        let original = try mode(meta)

        let linkedRoot = outside.appendingPathComponent("Linked root")
        try fm.createSymbolicLink(at: linkedRoot, withDestinationURL: root)
        RecordingSession.protectExistingSessions(root: linkedRoot)
        #expect(try mode(finished) == 0o755)
        RecordingSession.protectExistingSessions(root: root)

        #expect(try mode(finished) == 0o700)
        #expect(try mode(interrupted) == 0o700)
        #expect(try mode(meta) == original)
        for dir in [root, outside, unrelated, linked] {
            #expect(try mode(dir) == 0o755)
        }
    }

    /// Slashes would silently create nested directories and colons show up as
    /// slashes in Finder — a meeting called "Q3: plans / budget" must not
    /// scatter the recording across three folders.
    @Test("Path separators in a meeting title can't escape the folder")
    func titleCannotEscape() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let session = try RecordingSession(
            root: root,
            context: MeetingContext(title: "Q3: plans / budget\nsecond line", app: "Google Chrome"))
        let name = session.dir.lastPathComponent
        #expect(!name.contains("/") && !name.contains(":") && !name.contains("\n"))
        #expect(session.dir.deletingLastPathComponent().lastPathComponent
            == root.lastPathComponent, "the session must be a direct child of the root")
        #expect(name.contains("Q3 plans budget"))
    }

    @Test("A very long title is cut rather than left unreadable")
    func longTitleIsTrimmed() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let session = try RecordingSession(
            root: root,
            context: MeetingContext(title: String(repeating: "very long meeting ", count: 20),
                                    app: "zoom.us"))
        // Timestamp + 60 chars of title + " (zoom.us)", give or take a space.
        #expect(session.dir.lastPathComponent.count < 100)
        #expect(session.dir.lastPathComponent.hasSuffix("(zoom.us)"))
    }

    /// MEETONTRACK-145: a Meet call in Chrome was named after the helper
    /// process holding the mic, cut mid-word to "Google Chrome Helper (Ap".
    @Test("A browser helper is named after its app, never after the helper")
    func helperNamedAfterApp() {
        let helper = "/Applications/Google Chrome.app/Contents/Frameworks/Google Chrome Framework.framework"
            + "/Versions/142.0/Helpers/Google Chrome Helper (Aperitif).app"
        #expect(AudioProcesses.displayName(
            bundlePath: helper, localizedName: "Google Chrome Helper (Aperitif)") == "Google Chrome")
        #expect(AudioProcesses.displayName(
            bundlePath: nil, localizedName: "Google Chrome Helper (Aperitif)") == "Google Chrome")
        #expect(AudioProcesses.displayName(
            bundlePath: nil, localizedName: "Microsoft Edge Helper") == "Microsoft Edge")
        #expect(AudioProcesses.displayName(bundlePath: nil, localizedName: "zoom.us") == "zoom.us")
        #expect(AudioProcesses.displayName(bundlePath: nil, localizedName: nil) == nil)
    }

    @Test("A long name is cut at a word boundary, not mid-word")
    func cutAtWordBoundary() {
        let suffix = MeetingContext(app: "Google Chrome Helper (Aperitif)").folderSuffix
        #expect(suffix == "Google Chrome Helper")
        #expect(MeetingContext(app: String(repeating: "x", count: 30)).folderSuffix?.count == 24)
    }

    @Test("Two meetings in the same minute get separate folders")
    func collisionsAreSuffixed() throws {
        let root = try makeRoot()
        defer { try? FileManager.default.removeItem(at: root) }

        let context = MeetingContext(title: "Standup", app: "zoom.us")
        let first = try RecordingSession(root: root, context: context)
        let second = try RecordingSession(root: root, context: context)
        #expect(first.dir != second.dir)
        #expect(second.dir.lastPathComponent.hasSuffix("-2"))
    }

    @Test("meta.json carries the attendees and the link, not just the name")
    func metaCarriesTheDetails() throws {
        let context = MeetingContext(
            title: "Integration sync",
            app: "zoom.us",
            attendees: ["Anna", "Boris"],
            link: "https://zoom.us/j/123")
        let fields = context.metaFields

        #expect(fields["app"] as? String == "zoom.us")
        let calendar = try #require(fields["calendar"] as? [String: Any])
        #expect(calendar["attendees"] as? [String] == ["Anna", "Boris"])
        #expect(calendar["link"] as? String == "https://zoom.us/j/123")
        #expect(calendar["title"] as? String == "Integration sync")
    }
}
