import AppKit
import ApplicationServices

/// One watch owns only changes it made to a known-off setting. A screen reader
/// may already be using the app, and a failed query tells us nothing about that.
struct CallTreeRequests {
    static let manual = "AXManualAccessibility"
    static let enhanced = "AXEnhancedUserInterface"
    private var asked: [CFTypeRef] = []
    private var alreadyOn: [CFTypeRef] = []
    private var restore: [() -> Void] = []

    /// `app` is the owner when the element is a window.
    mutating func ask(_ element: CFTypeRef, app: CFTypeRef? = nil, read: (String) -> Bool?,
                      set: @escaping (String, Bool) -> Bool) {
        // Windows can change between scans. Never own more writes than we can undo at quit.
        guard restore.count < 33, !asked.contains(where: { CFEqual($0, element) }) else { return }
        // A window may not report the mode its app already has on.
        if let app, alreadyOn.contains(where: { CFEqual($0, app) }) { return }
        // Electron routes both app attributes to the same screen-reader mode. Read both before writing.
        let enhanced = app == nil ? read(Self.enhanced) : nil
        guard read(Self.manual) != true, enhanced != true else {
            asked.append(element)
            alreadyOn.append(element)
            return
        }
        // Apps that accept the manual switch may not let it be read. Without it Teams shows no controls.
        // A request that failed is tried again on the next pass.
        let owned = restore.count
        if set(Self.manual, true) {
            restore.append { _ = set(Self.manual, false) }
        }
        if enhanced == false, set(Self.enhanced, true) {
            restore.append { _ = set(Self.enhanced, false) }
        }
        if restore.count > owned { asked.append(element) }
    }

    mutating func reset() {
        let deadline = ContinuousClock.now + .milliseconds(1500)
        for undo in restore {
            guard ContinuousClock.now < deadline else { break }
            undo()
        }
        self = Self()
    }
}

/// One reader per recording. All AX objects stay on the worker, only observations cross over.
struct CallWindowReader {
    enum Presence { case seen, missing, minimized, hidden, outOfSight, noPermission, unreadable }
    struct Observation {
        var presence: Presence = .unreadable
        var reading: CallWindow?
    }

    private struct Target {
        let pid: pid_t
        let number: CGWindowID
        let window: AXUIElement
    }
    private var target: Target?
    private var requests = CallTreeRequests()
    static let nodeLimit = 4_000
    private var deadline = ContinuousClock.now
    private enum Failure: Error { case unreadable }

    private static let chromium: Set<String> = [
        "com.google.Chrome", "company.thebrowser.Browser", "company.thebrowser.dia",
        "com.brave.Browser", "com.microsoft.edgemac", "com.operasoftware.Opera",
        "com.vivaldi.Vivaldi", "org.chromium.Chromium", "ru.yandex.desktop.yandex-browser",
    ]

    private mutating func askTree(_ element: AXUIElement, app: NSRunningApplication, root: AXUIElement? = nil) throws {
        try checkTime(element)
        requests.ask(element, app: root, read: { key in
            var value: CFTypeRef?
            guard !Task.isCancelled, AXUIElementCopyAttributeValue(element, key as CFString, &value) == .success
            else { return nil }
            return value as? Bool
        }, set: { key, enabled in
            guard !app.isTerminated, !enabled || !Task.isCancelled else { return false }
            // Leave room for all 32 windows and the app inside the termination wait.
            if !enabled, AXUIElementSetMessagingTimeout(element, 0.04) != .success { return false }
            return AXUIElementSetAttributeValue(element, key as CFString, enabled ? kCFBooleanTrue : kCFBooleanFalse) == .success
        })
    }

    mutating func resetTrees() { requests.reset() }

    private static let attributes = [
        kAXRoleAttribute, kAXSubroleAttribute, kAXDescriptionAttribute, kAXTitleAttribute,
        kAXValueAttribute, kAXIdentifierAttribute, "AXDOMClassList", kAXChildrenAttribute, "AXDOMIdentifier",
    ] as [String]

    private func checkTime(_ element: AXUIElement) throws {
        guard !Task.isCancelled, ContinuousClock.now < deadline,
              AXUIElementSetMessagingTimeout(element, 0.1) == .success else { throw Failure.unreadable }
    }

    private func attribute(_ element: AXUIElement, _ key: String) throws -> CFTypeRef? {
        try checkTime(element)
        var value: CFTypeRef?
        switch AXUIElementCopyAttributeValue(element, key as CFString, &value) {
        case .success: return value
        case .noValue, .attributeUnsupported: return nil
        default: throw Failure.unreadable
        }
    }

    // Skip chat and browser controls before spending the pass on their descendants.
    static func tree<Element>(_ element: Element, service: CallWindow.Service, remaining: inout Int,
                              depth: Int = 0, read: (Element) throws -> (CallWindow.Node, [Element])) throws -> CallWindow.Node {
        guard remaining > 0, depth <= 48 else { throw Failure.unreadable }
        remaining -= 1
        let (header, children) = try read(element)
        if service == .meet && CallWindow.skipMeet(header) { return header }
        // Zoom's gallery wraps tiles in another tab group. A described tile is complete.
        if service == .zoom && header.role == "AXTabGroup" && header.text.contains(",") { return header }
        var node = header
        for item in children {
            node.children.append(try tree(item, service: service, remaining: &remaining, depth: depth + 1, read: read))
        }
        return node
    }

    private func copyNode(_ element: AXUIElement) throws -> (CallWindow.Node, [AXUIElement]) {
        try checkTime(element)
        var raw: CFArray?
        guard AXUIElementCopyMultipleAttributeValues(
            element, Self.attributes as CFArray, AXCopyMultipleAttributeOptions(rawValue: 0), &raw) == .success,
              let values = raw as? [AnyObject], values.count == Self.attributes.count,
              let role = values[0] as? String else { throw Failure.unreadable }
        if role == "AXTextField" || role == "AXTextArea" { return (.init(role), []) }
        func string(_ i: Int) -> String? {
            guard let s = values[i] as? String, !s.isEmpty, s.utf8.count <= 1024 else { return nil }
            return s
        }
        let text: String?
        switch role {
        case "AXStaticText": text = string(4) ?? string(3) ?? string(2)
        case "AXWindow", "AXWebArea": text = string(3) ?? string(2)
        default: text = string(2) ?? string(3)
        }
        let node = CallWindow.Node(role, text ?? "", id: string(8) ?? string(5) ?? "", subrole: string(1) ?? "",
                                   classes: values[6] as? [String] ?? [])
        return (node, (values[7] as? [AXUIElement] ?? []).filter { !CFEqual($0, element) })
    }

    static func service(bundle: String, title: String, id: String) -> CallWindow.Service? {
        if bundle == "us.zoom.xos" {
            return id.hasPrefix("zm.meeting") || title.hasPrefix("Zoom Meeting") ||
                title.hasPrefix("Zoom Webinar") || title == "zoom floating video window" ? .zoom : nil
        }
        if bundle.hasPrefix("com.microsoft.teams") { return .teams }
        if title.range(of: #"\bMicrosoft Teams\b|\|\s*Teams\b"#, options: .regularExpression) != nil { return .teams }
        return title.range(of: #"\bMeet\b"#, options: .regularExpression) == nil ? nil : .meet
    }

    // AX omits windows on other Spaces. Bind to a unique WindowServer number by
    // process and frame, and require independent evidence of its disappearance.
    private func windows(_ pid: pid_t) throws -> [[String: Any]] {
        guard let all = CGWindowListCopyWindowInfo(.optionAll, kCGNullWindowID) as? [[String: Any]],
              !all.isEmpty else { throw Failure.unreadable }
        return all.filter { $0[kCGWindowOwnerPID as String] as? pid_t == pid }
    }

    private func targetAlive() throws -> Bool {
        guard let target else { return false }
        return try windows(target.pid).contains { $0[kCGWindowNumber as String] as? CGWindowID == target.number }
    }

    private func number(_ window: AXUIElement, pid: pid_t) throws -> CGWindowID? {
        guard let position = try attribute(window, kAXPositionAttribute),
              let size = try attribute(window, kAXSizeAttribute),
              CFGetTypeID(position) == AXValueGetTypeID(), CFGetTypeID(size) == AXValueGetTypeID() else { return nil }
        var point = CGPoint.zero, dimensions = CGSize.zero
        guard AXValueGetValue(position as! AXValue, .cgPoint, &point),
              AXValueGetValue(size as! AXValue, .cgSize, &dimensions) else { return nil }
        let frame = CGRect(origin: point, size: dimensions)
        let matches = try windows(pid).filter { row in
            guard let bounds = row[kCGWindowBounds as String] as? [String: Any] else { return false }
            return CGRect(dictionaryRepresentation: bounds as CFDictionary) == frame
        }
        return matches.count == 1 ? matches[0][kCGWindowNumber as String] as? CGWindowID : nil
    }

    mutating func read(families: [String]) -> Observation {
        guard !Task.isCancelled, AXIsProcessTrusted() else { return Observation(presence: .noPermission) }
        deadline = .now + .milliseconds(350)
        do {
            let observation = try scan(families: families)
            guard !Task.isCancelled, ContinuousClock.now < deadline, AXIsProcessTrusted() else { return Observation() }
            return observation
        } catch { return Observation() }
    }

    // AX can omit a window on another Space. Only search its app again after it really closed.
    static func windowsToRead<Window>(_ list: [Window], matches: (Window) -> Bool,
                                      stillAlive: () throws -> Bool) rethrows -> (windows: [Window], bound: Bool)? {
        if let window = list.first(where: matches) { return ([window], true) }
        if try stillAlive() { return nil }
        return (list, false)
    }

    private mutating func scan(families: [String]) throws -> Observation {
        var remaining = Self.nodeLimit
        let ids = ["us.zoom.xos", "com.microsoft.teams2", "com.microsoft.teams"] + MicActivityMonitor.browsers
        let apps: [NSRunningApplication]
        if let target {
            apps = [NSRunningApplication(processIdentifier: target.pid)].compactMap { $0 }
        } else {
            apps = ids.filter { id in
                !id.hasSuffix(".helper") && id != "com.apple.WebKit.GPU" && families.contains {
                    !$0.isEmpty && (id.hasPrefix($0) || (id == "com.apple.Safari" && $0 == "com.apple.WebKit.GPU"))
                }
            }.flatMap { NSRunningApplication.runningApplications(withBundleIdentifier: $0) }
            guard apps.count == 1 else { return Observation() }
        }
        for app in apps {
            let pid = app.processIdentifier
            guard !app.isHidden, let bundle = app.bundleIdentifier else { return Observation(presence: .hidden) }
            let root = AXUIElementCreateApplication(pid)
            // Teams only exposes the controls that identify a call after the request.
            let teams = bundle.hasPrefix("com.microsoft.teams")
            if teams { try askTree(root, app: app) }
            guard let list = try attribute(root, kAXWindowsAttribute) as? [AXUIElement],
                  list.count <= 32 else { return Observation() }
            guard let search = try Self.windowsToRead(list, matches: { window in
                target.map { CFEqual(window, $0.window) } ?? false
            }, stillAlive: targetAlive) else { return Observation(presence: .outOfSight) }
            var candidate: (AXUIElement, CallWindow)?
            for window in search.windows {
                let title = try attribute(window, kAXTitleAttribute) as? String ?? ""
                let id = try attribute(window, kAXIdentifierAttribute) as? String ?? ""
                guard let service = Self.service(bundle: bundle, title: title, id: id) else {
                    if search.bound { return Observation(presence: .outOfSight) }
                    continue
                }
                guard try attribute(window, kAXMinimizedAttribute) as? Bool == false else {
                    return Observation(presence: .minimized)
                }
                if teams || Self.chromium.contains(bundle) {
                    if !teams { try askTree(root, app: app) }
                    // Some Chromium builds expose only browser chrome until the window asks too.
                    try askTree(window, app: app, root: root)
                }
                let node = try Self.tree(window, service: service, remaining: &remaining, read: copyNode)
                if service == .teams && !node.contains({ $0.callControl }) {
                    if search.bound { return Observation(presence: .outOfSight) }
                    continue
                }
                let reading = CallWindow.parse(service, node, bound: search.bound)
                if search.bound { return Observation(presence: .seen, reading: reading) }
                guard !reading.participants.isEmpty || !reading.speaking.isEmpty else { continue }
                guard candidate == nil else { return Observation() }
                candidate = (window, reading)
            }
            if let (window, reading) = candidate {
                if !reading.participants.isEmpty, let number = try number(window, pid: pid) {
                    target = Target(pid: pid, number: number, window: window)
                    return Observation(presence: .seen, reading: reading)
                }
                return Observation(reading: reading)
            }
            return Observation(presence: target == nil ? .unreadable : .missing)
        }
        return Observation(presence: try targetAlive() ? .outOfSight : .missing)
    }
}

/// Absence needs consecutive, fresh observations from the same recording.
struct CallWindowEnd {
    static let absence: TimeInterval = 8
    private var seen = false
    private var firstMissing: Date?
    private var lastMissing: Date?

    mutating func observe(_ presence: CallWindowReader.Presence, at now: Date) {
        if presence == .seen { seen = true }
        guard seen, presence == .missing else {
            firstMissing = nil
            lastMissing = nil
            return
        }
        if now.timeIntervalSince(lastMissing ?? .distantPast) > 2 { firstMissing = now }
        lastMissing = now
    }

    func ended(at now: Date, lastSystemSoundAt: Date? = nil, lastMicSpeechAt: Date? = nil) -> Bool {
        guard let firstMissing, let lastMissing else { return false }
        let quietSince = max(firstMissing, lastSystemSoundAt ?? firstMissing, lastMicSpeechAt ?? firstMissing)
        return lastMissing.timeIntervalSince(quietSince) >= Self.absence && now.timeIntervalSince(lastMissing) <= 2
    }
}

@MainActor
final class CallWindowMonitor {
    private typealias Worker = (task: Task<Void, Never>, finished: DispatchGroup)
    // A resume or new recording must not mistake the previous reader's setting for a screen reader's.
    private static var stopping: Worker?
    private var worker: Worker?
    var isReading: Bool { worker != nil }
    private var origin: Date?
    private(set) var speakers = CallSpeakers()
    var end = CallWindowEnd()

    func begin(families: [String], enabled: Bool) {
        origin = Date()
        update(families: families, enabled: enabled)
    }

    func update(families: [String], enabled: Bool, paused: Bool = false) {
        guard let origin else { return }
        guard enabled else {
            stop()
            speakers = CallSpeakers()
            return
        }
        if paused {
            stop()
            speakers.record(nil, at: Int(Date().timeIntervalSince(origin) * 1000))
            return
        }
        guard worker == nil else { return }
        if speakers.turns.isEmpty {
            speakers = CallSpeakers(owners: [Config.userName(), NSFullUserName()].compactMap { $0 })
        }
        let previous = Self.stopping?.task
        Self.stopping = nil
        let finished = DispatchGroup()
        finished.enter()
        let task = Task.detached(priority: .utility) { [weak self] in
            var reader = CallWindowReader()
            defer {
                reader.resetTrees()
                finished.leave()
            }
            await previous?.value
            var apps = families
            while !Task.isCancelled {
                // A calendar start may precede the app taking the microphone.
                if apps.isEmpty { apps = await MicActivityMonitor.sample(Config.autoRecord()).families }
                let now = Date()
                let result = reader.read(families: apps)
                guard !Task.isCancelled, let self else { return }
                // Quit can wait for cleanup on the main thread. The worker must never wait for it.
                Task { @MainActor in
                    guard self.worker?.finished === finished else { return }
                    self.observe(result, at: now)
                }
                try? await Task.sleep(for: .milliseconds(400))
            }
        }
        worker = (task, finished)
    }

    func observe(_ result: CallWindowReader.Observation, at now: Date) {
        guard let origin else { return }
        end.observe(result.presence, at: now)
        speakers.record(result.reading, at: Int(now.timeIntervalSince(origin) * 1000))
    }

    static func finishForTermination() {
        _ = stopping?.finished.wait(timeout: .now() + 2)
    }

    func stop() {
        if let worker {
            worker.task.cancel()
            Self.stopping = worker
            self.worker = nil
        }
        end = CallWindowEnd()
    }

    func save(to dir: URL, audioStart: Date) throws {
        guard let origin, !speakers.turns.isEmpty else { return }
        let offset = Int(origin.timeIntervalSince(audioStart) * 1000)
        let existing = SpeakerNames.read(from: dir)
        if existing == nil, FileManager.default.fileExists(atPath: dir.appendingPathComponent(SpeakerNames.file).path) {
            throw CocoaError(.fileReadCorruptFile)
        }
        var names = existing ?? SpeakerNames()
        if existing == nil { names.windowOnly = true }
        names.pendingTurns = speakers.turns.map {
            .init(start: $0.start + offset, end: $0.end + offset, name: $0.name)
        }
        try names.write(to: dir)
    }
}
