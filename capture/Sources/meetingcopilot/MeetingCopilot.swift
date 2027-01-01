import AppKit
import ArgumentParser
import FluidAudio
import Foundation

@main
struct MeetingCopilot: ParsableCommand {
    static let configuration = CommandConfiguration(
        commandName: "meetingcopilot",
        abstract: "Local meeting recorder + transcriber. Records mic and system audio as two tracks, then transcribes on-device.",
        subcommands: [
            Run.self, Setup.self, Doctor.self, Install.self, Sessions.self, ProcessSession.self,
            Record.self, TranscribeAudio.self, STTOptions.self, STTDownload.self, STTCheck.self,
            PermissionsCommand.self,
        ],
        defaultSubcommand: Run.self
    )
}

struct Run: ParsableCommand {
    static let configuration = CommandConfiguration(
        commandName: "run",
        abstract: "Run the menu-bar daemon (default)."
    )

    @Option(name: .long, help: "Recordings root directory (overrides the config file).")
    var out: String?

    func run() throws {
        // ArgumentParser invokes run() on the main thread; promote that fact
        // to the type system so AppKit calls are cleanly isolated.
        try MainActor.assumeIsolated { try runMain() }
    }

    @MainActor
    private func runMain() throws {
        // Someone already recording is the answer to "start meetingcopilot": show them
        // its window rather than starting a second recorder beside it.
        if SingleInstance.handOverToRunningCopy() {
            FileHandle.standardError.write(Data("meetingcopilot is already running\n".utf8))
            return
        }

        // The release image is deliberately read-only. Offer the ordinary Mac
        // installation before anything stores a path to that temporary volume.
        InterfaceLanguage.adoptFromSystem()
        let app = NSApplication.shared
        app.setActivationPolicy(Config.dockIcon() ? .regular : .accessory)
        app.applicationIconImage = BrandIcon.image(size: 512, color: nil)
        if ApplicationRelocation.offerMoveIfNeeded() { return }

        // A copy started from a shell is not its own responsible process, so
        // everything it asks macOS for is billed to the terminal: the grants
        // land on Ghostty or Terminal, MeetingCopilot.app never appears in the
        // permission lists, and the setup window reads the terminal's answers
        // back as if they were its own — green rows for grants this program
        // does not have (.issues/rca-002, and measured again with a signed
        // bundle on 19 August 2026). The README's `meetingcopilot setup` is exactly
        // that shell, on exactly the machine where nothing is granted yet.
        //
        // So the command opens the app and steps aside. What it was asked to
        // do still happens: `meetingcopilot setup` has already marked setup pending,
        // and the copy LaunchServices starts opens the window itself.
        if Runtime.shouldHandOffToBundle(bundle: Runtime.appBundle), let bundle = Runtime.appBundle {
            // Rebuilt from this command's own options rather than forwarded
            // from the command line: `meetingcopilot setup` reaches here through
            // `Run.parse([])`, and passing "setup" on would send the new copy
            // looking for a running app that is itself.
            let forwarded = ["run"] + (out.map { ["--out", $0] } ?? [])
            if Runtime.handOffToBundle(bundle, arguments: forwarded) {
                FileHandle.standardError.write(Data(
                    "opened MeetingCopilot.app — permissions belong to the app, not to this terminal\n".utf8))
                return
            }
            // Carrying on is better than refusing to start, but the grants
            // this copy collects are the terminal's and someone should know.
            let warning = "warning: could not open MeetingCopilot.app; running here instead, and macOS "
                + "will attribute any permission granted now to this terminal rather than "
                + "to meetingcopilot\n"
            FileHandle.standardError.write(Data(warning.utf8))
        }

        // An explicit first-run choice precedes every persistent window and
        // permission check, preselected from the Mac's first language.
        // Cancelling starts neither the recorder nor setup. The assistant's
        // service starts first: an installer waiting for it must not time out
        // while someone reads the dialog.
        LocalServer.shared.start()
        guard FirstLaunchLanguage.confirmIfNeeded() else {
            LocalServer.shared.stop()
            return
        }

        // Keep the command line pointing at this bundle, so agents and
        // scripts reach the same signed program the app runs.
        if case .success(true) = AgentCLI.install() {
            FileHandle.standardError.write(Data(
                "pointed \(AgentCLI.path.path) at this app\n".utf8))
        }

        let root = Config.resolveRoot(cliOverride: out)

        // An app is started in `/`, and every process we spawn inherits that.
        // An agent CLI started at the root of the disk goes looking around it,
        // and macOS bills the privacy prompts it earns to us — we are the
        // responsible process for everything we launch. Sit in the recordings
        // folder instead, which is the only place we have business in.
        try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        FileManager.default.changeCurrentDirectoryPath(root.path)
        Task.detached(priority: .background) {
            RecordingSession.protectExistingSessions(root: root)
        }

        // Start after any handoff or move from the disk image, but before the
        // first setup window can report that it appeared.

        // Non-blocking: permissions prompt on first recording, so warnings at
        // startup are informational, not fatal.
        let checks = DoctorReport.run(recordingsRoot: root, includeBackendChecks: false)
        let startupAction = DoctorReport.startupAction(checks: checks, setupPending: SetupState.isPending)
        if !DoctorReport.allOK(checks) {
            FileHandle.standardError.write(Data("startup checks failed:\n".utf8))
            DoctorReport.print(checks)
            // A failed permission is exactly what the first-run window exists
            // to repair. `meetingcopilot setup` also resets this marker before launching,
            // so a denied grant can never make the repair UI unreachable.
            if startupAction == .refuse {
                let alert = NSAlert()
                alert.messageText = localised(
                    "MeetOnTrack could not start",
                    "MeetOnTrack не удалось запуститься")
                alert.informativeText = checks.compactMap { check in
                    guard case .fail(let why) = check.status else { return nil }
                    return "\(check.name): \(why)" + (check.remediation.map { "\n" + $0 } ?? "")
                }.joined(separator: "\n\n")
                alert.runModal()
                throw ExitCode(1)
            }
        }

        // Settled before the first window is built, and never again: every
        // label, menu item and banner reads it as it is created, so a language
        // that changed underneath them would leave one window in each. It is
        // the same promise the Dock icon and the startup window make — the
        // setting takes effect at the next launch, and the window says so.
        // Interface language and the NSApplication were settled before the
        // possible move-from-DMG prompt; no window existed before that point.
        // .regular puts meetingcopilot in the Dock and in ⌘-Tab. That's the point: the
        // menu bar is not a dependable place for the only control surface of a
        // recorder — when it fills up macOS parks the status item off-screen
        // and it stays clickable but invisible. The Dock can't be crowded out.
        let controller = AppController(root: root, repairPermissions: startupAction == .setup)

        // NSApp holds its delegate weakly, and a Dock icon is useless if
        // clicking it does nothing.
        let delegate = AppDelegate()
        delegate.onReopen = { alreadyActive in
            MainActor.assumeIsolated { controller.toggleWindow(alreadyActive: alreadyActive) }
        }
        delegate.onTerminate = { MainActor.assumeIsolated { controller.finishForTermination() } }
        // Asked before the quit rather than after it, which is the whole
        // difference: onTerminate saves the session, this decides whether the
        // meeting should be interrupted at all.
        delegate.quitGate = QuitGate(
            recordingElapsed: { MainActor.assumeIsolated { controller.recordingElapsed } })
        delegate.onShowSettings = { MainActor.assumeIsolated { controller.showSettings() } }
        delegate.onShowSetup = { MainActor.assumeIsolated { controller.showSetup() } }
        controller.onSetupAvailable = { available in
            MainActor.assumeIsolated { delegate.setupAvailable(available) }
        }
        delegate.onCheckForUpdates = { MainActor.assumeIsolated { controller.checkForUpdates() } }
        delegate.onShowAbout = { MainActor.assumeIsolated { controller.showAbout() } }
        app.delegate = delegate
        app.mainMenu = Self.mainMenu(settingsTarget: delegate)

        let sigint = DispatchSource.makeSignalSource(signal: SIGINT, queue: .main)
        sigint.setEventHandler {
            FileHandle.standardError.write(Data("\nshutting down\n".utf8))
            MainActor.assumeIsolated { controller.shutdown() }
        }
        sigint.resume()
        signal(SIGINT, SIG_IGN)

        // Logout, restart, `launchctl kickstart -k`, `meetingcopilot install
        // --uninstall` — all of them send SIGTERM, and the default action for
        // it kills us outright. PCM capture is recoverable after a hard kill,
        // but handling SIGTERM still turns a reboot into a clean stop with a
        // finished meta.json instead of work the next launch has to adopt.
        let sigterm = DispatchSource.makeSignalSource(signal: SIGTERM, queue: .main)
        sigterm.setEventHandler {
            FileHandle.standardError.write(Data("\nSIGTERM — finalizing\n".utf8))
            MainActor.assumeIsolated { controller.shutdown() }
        }
        sigterm.resume()
        signal(SIGTERM, SIG_IGN)

        // Start/stop from a hotkey tool: kill -USR1 $(pgrep -x meetingcopilot)
        let sigusr1 = DispatchSource.makeSignalSource(signal: SIGUSR1, queue: .main)
        sigusr1.setEventHandler {
            MainActor.assumeIsolated { controller.toggleRecording() }
        }
        sigusr1.resume()
        signal(SIGUSR1, SIG_IGN)

        FileHandle.standardError.write(Data(
            "meetingcopilot up · recordings → \(root.path) · ^C to quit\n".utf8
        ))
        app.run()
        // Retained until the run loop exits: NSApp's delegate reference is
        // weak, and a deallocated one silently stops handling Dock clicks.
        withExtendedLifetime(delegate) {}
    }

    /// A .regular app owns the menu bar while it's focused, and without a main
    /// menu that bar is empty — no ⌘Q, no window menu. This is the minimum
    /// that makes the app behave like an app.
    @MainActor
    static func mainMenu(settingsTarget: AppDelegate) -> NSMenu {
        let main = NSMenu()

        let appItem = NSMenuItem()
        let appMenu = NSMenu()
        // First in the menu, where every Mac puts it.
        let about = NSMenuItem(
            title: localised("About MeetOnTrack", "О MeetOnTrack"),
            action: #selector(AppDelegate.showAboutClicked(_:)),
            keyEquivalent: ""
        )
        about.target = settingsTarget
        appMenu.addItem(about)
        appMenu.addItem(.separator())
        // ⌘, is where every Mac user looks for settings, and it only works
        // from the main menu — the status item's copy of it is live just
        // while that menu is open.
        let settings = NSMenuItem(
            title: localised("Settings…", "Настройки…"),
            action: #selector(AppDelegate.showSettingsClicked(_:)),
            keyEquivalent: ","
        )
        settings.target = settingsTarget
        appMenu.addItem(settings)
        // Present only while there is a first run to finish; the delegate
        // keeps it so it can be taken away again. See `setupAvailable`.
        let setup = NSMenuItem(
            title: localised("Setup…", "Первая настройка…"),
            action: #selector(AppDelegate.showSetupClicked(_:)),
            keyEquivalent: ""
        )
        setup.target = settingsTarget
        settingsTarget.setupItem = setup
        // Answered here as well as by the controller, because the menu is
        // built after the controller has already asked once: an item that is
        // born visible on a machine that finished setup last month is visible
        // until something else happens to change it.
        setup.isHidden = !SetupState.isPending
        appMenu.addItem(setup)
        let updates = NSMenuItem(
            title: localised("Check for updates…", "Проверить обновления…"),
            action: #selector(AppDelegate.checkForUpdatesClicked(_:)),
            keyEquivalent: ""
        )
        updates.target = settingsTarget
        appMenu.addItem(updates)
        appMenu.addItem(.separator())
        // Quit routes through terminate so the delegate is asked first — it
        // stops to ask when a meeting is being recorded — and so
        // applicationWillTerminate closes a live recording properly rather
        // than truncating it.
        appMenu.addItem(withTitle: localised("Quit MeetOnTrack", "Завершить MeetOnTrack"),
                        action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appItem.submenu = appMenu
        main.addItem(appItem)

        // The assistant window is a web page: without these, ⌘C and ⌘V do
        // nothing in its text fields.
        let editItem = NSMenuItem()
        let editMenu = NSMenu(title: localised("Edit", "Правка"))
        editMenu.addItem(withTitle: localised("Undo", "Отменить"), action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: localised("Redo", "Повторить"), action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(.separator())
        editMenu.addItem(withTitle: localised("Cut", "Вырезать"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: localised("Copy", "Скопировать"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: localised("Paste", "Вставить"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: localised("Select All", "Выбрать все"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editItem.submenu = editMenu
        main.addItem(editItem)

        let windowItem = NSMenuItem()
        let windowMenu = NSMenu(title: localised("Window", "Окно"))
        windowMenu.addItem(withTitle: localised("Close", "Закрыть"),
                           action: #selector(NSWindow.performClose(_:)), keyEquivalent: "w")
        windowMenu.addItem(withTitle: localised("Minimise", "Убрать в Dock"),
                           action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowItem.submenu = windowMenu
        main.addItem(windowItem)

        return main
    }
}

/// Whether ⌘Q may go straight through, asked without AppKit in the room.
///
/// The rule is the same one `UpdateGate` holds for Sparkle — a meeting outranks
/// whatever else the program was asked to do — and it lives in its own type for
/// the same reason: a modal panel cannot be tested, and the question it asks
/// can be.
struct QuitGate {
    enum Decision: Equatable {
        case quitNow
        /// Ask first, and say how long the recording has been running: the
        /// number is what makes the choice an informed one.
        case ask(elapsed: TimeInterval)
    }

    private let recordingElapsed: () -> TimeInterval?

    init(recordingElapsed: @escaping () -> TimeInterval? = { nil }) {
        self.recordingElapsed = recordingElapsed
    }

    func decide() -> Decision {
        guard let elapsed = recordingElapsed() else { return .quitNow }
        return .ask(elapsed: elapsed)
    }
}

/// Dock behaviour. Clicking the icon of a running app sends a reopen, which is
/// how the window comes back after you close it; and meetingcopilot must not quit just
/// because its only window was closed — it's a recorder, the window is a view
/// onto it.
final class AppDelegate: NSObject, NSApplicationDelegate {
    /// Called on a Dock click, with `alreadyActive` false when that click was
    /// the one that brought meetingcopilot forward.
    var onReopen: ((_ alreadyActive: Bool) -> Void)?
    var onTerminate: (() -> Void)?
    /// The app menu's Settings item hangs off the delegate because it is the
    /// only NSObject in the picture — AppController is a plain class, and a
    /// menu item needs a target it can send a selector to.
    var onShowSettings: (() -> Void)?
    var onShowSetup: (() -> Void)?
    var onCheckForUpdates: (() -> Void)?
    var onShowAbout: (() -> Void)?
    /// Answers whether ⌘Q needs to ask first. The default gate knows of no
    /// recording, which is the right answer for a delegate nobody wired up.
    var quitGate = QuitGate()

    private var becameActiveAt = Date.distantPast

    func applicationDidBecomeActive(_ notification: Notification) {
        becameActiveAt = Date()
    }

    /// Clicking the Dock icon of an app that's already in front should put the
    /// window away again — show, hide, show. The catch is that AppKit
    /// activates the app *before* asking us, so `NSApp.isActive` is true
    /// either way; the only thing that separates "already working in meetingcopilot"
    /// from "just switched to it" is how long ago activation happened.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows: Bool) -> Bool {
        let justActivated = Date().timeIntervalSince(becameActiveAt) < 0.3
        onReopen?(!justActivated)
        return true
    }

    func applicationShouldTerminateAfterLastWindowClosed(_ sender: NSApplication) -> Bool {
        false
    }

    /// Quitting a recorder mid-meeting is not an ordinary quit. What survives
    /// is the part people assume is at risk — `applicationWillTerminate` closes
    /// the session properly and it is transcribed like any other — and what is
    /// lost is the part nobody thinks about: everything said between this quit
    /// and the next launch, which cannot be recovered from anywhere. So the
    /// alert leads with the elapsed time and then says exactly that (.issues/005,
    /// where a quit during a call cost three minutes of it).
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        guard case .ask(let elapsed) = quitGate.decide() else { return .terminateNow }

        let running = AppController.format(elapsed)
        let alert = NSAlert()
        alert.messageText = localised(
            "Quit while a recording is running? It has been going for \(running).",
            "Выйти во время записи? Она идёт уже \(running).")
        alert.informativeText = localised(
            """
            Quitting stops the recording and saves it — nothing recorded so far is lost, \
            and it will be transcribed like any other session. But nothing is recorded \
            after this until meetingcopilot runs again.
            """,
            """
            При выходе запись остановится и сохранится — записанное не пропадёт \
            и будет расшифровано, как любая другая сессия. Но дальше, до следующего \
            запуска meetingcopilot, ничего записываться не будет.
            """)
        alert.addButton(withTitle: localised(
            "Quit and save the recording", "Выйти и сохранить запись"))
        alert.addButton(withTitle: localised("Keep recording", "Продолжить запись"))
        return alert.runModal() == .alertFirstButtonReturn ? .terminateNow : .terminateCancel
    }

    func applicationWillTerminate(_ notification: Notification) {
        onTerminate?()
    }

    /// The app menu's **Setup…**, kept so that it can be taken away once the
    /// first run is over and put back when `meetingcopilot setup` asks for it again.
    var setupItem: NSMenuItem?

    func setupAvailable(_ available: Bool) {
        setupItem?.isHidden = !available
    }

    @objc func showSettingsClicked(_ sender: Any?) { onShowSettings?() }
    @objc func showSetupClicked(_ sender: Any?) { onShowSetup?() }
    @objc func checkForUpdatesClicked(_ sender: Any?) { onCheckForUpdates?() }
    @objc func showAboutClicked(_ sender: Any?) { onShowAbout?() }
}

struct Doctor: ParsableCommand {
    static let configuration = CommandConfiguration(
        abstract: "Check microphone, system audio, and recordings folder."
    )

    func run() throws {
        let checks = DoctorReport.run(recordingsRoot: Config.resolveRoot(cliOverride: nil))
        DoctorReport.print(checks)
        if !DoctorReport.allOK(checks) {
            throw ExitCode(1)
        }
    }
}

/// Owns the menu bar, the current recording session, and the elapsed-time
/// ticker. All state transitions happen on the main actor.
@MainActor
final class AppController {
    private let root: URL
    private let menuBar = MenuBarController(visible: Config.menuBarIcon())
    private let window = StatusWindow()
    /// Built on first use. It is thirty-odd controls, and meetingcopilot spends nearly
    /// all of its life recording rather than being configured.
    private lazy var settings: SettingsWindow = {
        let window = SettingsWindow()
        window.isRecording = { [weak self] in self?.isRecording == true }
        return window
    }()
    /// Built on first use, like the others, and for a stronger reason: most
    /// copies of meetingcopilot will never be asked who wrote them.
    private lazy var aboutWindow = AboutWindow()
    private lazy var setupWindow: SetupWindow = {
        let setup = SetupWindow()
        setup.isRecording = { [weak self] in self?.isRecording == true }
        setup.onShowSettings = { [weak self] in self?.showSettings() }
        setup.onFinished = { [weak self] in
            // The wizard has just covered this install, even when dismissed
            // with Later: no second check behind the person's back.
            if let build = SetupState.currentBuild { SetupState.rememberCheckedBuild(build) }
            self?.startAutomaticFeatures(requestCalendarAccess: false)
            self?.offerSetup()
            self?.showWindow()
            AssistantLink.open()
        }
        return setup
    }()
    /// Sparkle, and meetingcopilot's rule that a meeting outranks an update. Lazy for
    /// the same reason the windows are: most of meetingcopilot's life is spent
    /// recording, and the updater is only ever touched from a menu or a timer.
    private lazy var updates = AppUpdates(
        gate: UpdateGate(isRecording: { [weak self] in self?.isRecording == true })
    )
    /// The assistant server's release offer, in the menu and one banner per version.
    private lazy var releaseNotice = ReleaseNotice { [weak self] in self?.menuBar.updateRelease($0) }
    /// What the menu bar flags: delivery from the server, capture from this
    /// recording (MEETONTRACK-189 P2-21).
    private lazy var deliveryAttention = DeliveryAttention { [weak self] line, link in
        self?.deliveryLine = line
        self?.deliveryLink = link
        self?.refreshAttention()
    }
    private var deliveryLine: String?
    /// The assistant query that opens the report waiting for the person (MEETONTRACK-211).
    private var deliveryLink: String?
    private var captureLines: [String: String] = [:]

    private func refreshAttention() {
        let capture = ["far-end", "microphone"].compactMap { captureLines[$0] }
        menuBar.updateAttention(capture, delivery: deliveryLine)
    }

    private func setCaptureAttention(_ key: String, _ line: String?) {
        captureLines[key] = line
        refreshAttention()
    }
    private let transcription = TranscriptionCoordinator()
    private let liveTranscription = LiveTranscriptionCoordinator()
    private let liveTranscriptExporter = LiveTranscriptExporter()
    private let calendar: CalendarWatcher?
    private let autoRecord: AutoRecordController
    private var session: RecordingSession? {
        didSet {
            let live = session != nil
            TranscriptionCoordinator.recordingLive.withLock { $0 = live }
        }
    }
    /// The meeting_id this recording publishes in the live file: the session `record --session` names.
    private var liveSessionID: String?
    private var manualStart: Task<Void, Never>?
    /// Whether a meeting is being recorded. The session itself stays private —
    /// four things need this one fact about it (the settings form, the setup
    /// form, the update gate, and the quit alert) and none of them need the
    /// session.
    var isRecording: Bool { session != nil || manualStart != nil }
    /// How long the current recording has been running, or nil when there is
    /// none. Both facts in one answer, because whoever is about to be
    /// interrupted needs the number and not just the yes.
    var recordingElapsed: TimeInterval? {
        session.map { Date().timeIntervalSince($0.startedAt) }
    }
    private var ticker: Timer?
    private lazy var recordings = RecordingsWindow(root: root)
    private var network: NetworkMonitor?
    private var setupRequestObserver: NSObjectProtocol?
    private var assistantRequestObserver: NSObjectProtocol?
    /// How the app menu is told whether to offer **Setup…**; the status
    /// item's own menu is reached directly.
    var onSetupAvailable: ((Bool) -> Void)?
    /// The live-transcript switch is on the status window and in the setup
    /// form, which is in two windows; whichever one is used, the others have
    /// to agree.
    private var configWatch: ConfigWatch.Token?
    private var recordRequestObserver: NSObjectProtocol?
    private var activateObserver: NSObjectProtocol?
    private var workspaceObservers: [NSObjectProtocol] = []
    /// App Nap throttles timers, network and IPC for an app nobody is looking
    /// at — which is meetingcopilot's normal condition and exactly when it must not be
    /// slow. A recorder that answers a request three seconds late has already
    /// missed the beginning of the meeting.
    private var awake: NSObjectProtocol?
    /// Held only while recording: the Mac may sleep between meetings, but not
    /// in the middle of one. Closing the lid still sleeps, see `willSleep`.
    private var recordingActivity: NSObjectProtocol?
    private var automaticFeaturesStarted = false
    /// When the shared config file last changed. The speech choice is saved
    /// by the assistant, another process, so the change is noticed here.
    private var configChangedAt: Date?
    private var speechCheckedAt = Date.distantPast
    private var speechReady = false

    init(root: URL, repairPermissions: Bool) {
        self.root = root
        // Models are downloaded only by `stt-download`, on the person's
        // request in Getting started; FluidAudio must never fetch one as a
        // side effect of loading.
        ModelHub.offlineMode = true
        configChangedAt = Self.configModified()

        let settings = Config.autoRecord()
        // The calendar is worth reading for names even when it isn't a
        // trigger: "Integration sync (zoom.us)" beats "20:39" in a folder list
        // whether or not the event is what started the recording.
        calendar = (Config.useCalendar() || settings.calendar) ? CalendarWatcher() : nil
        autoRecord = AutoRecordController(settings: settings, calendar: calendar)

        menuBar.onToggle = { [weak self] in self?.toggle() }
        menuBar.onTogglePause = { [weak self] in self?.togglePause() }
        menuBar.onToggleAutoRecord = { [weak self] in self?.toggleAutoRecord() }
        menuBar.onOpenFolder = { [weak self] in self?.openFolder() }
        menuBar.onShowRecordings = { [weak self] in self?.showRecordings() }
        menuBar.onShowWindow = { [weak self] in self?.showWindow() }
        menuBar.onOpenAssistant = { AssistantLink.open() }
        menuBar.onOpenAttention = { [weak self] in AssistantLink.open(query: self?.deliveryLink) }
        menuBar.onShowSettings = { [weak self] in self?.showSettings() }
        menuBar.onShowSetup = { [weak self] in self?.showSetup() }
        menuBar.onCheckForUpdates = { [weak self] in self?.updates.checkForUpdates() }
        menuBar.onInstallRelease = { [weak self] in self?.releaseNotice.install() }
        menuBar.onShowAbout = { [weak self] in self?.showAbout() }
        menuBar.onQuit = { NSApp.terminate(nil) }
        menuBar.update(state: .idle, elapsed: nil)
        menuBar.updatesAvailable(updates.isAvailable)

        window.onToggle = { [weak self] in self?.toggle() }
        window.onTogglePause = { [weak self] in self?.togglePause() }
        window.onToggleAutoRecord = { [weak self] in self?.toggleAutoRecord() }
        window.onKeepRecording = { [weak self] in self?.autoRecord.keepRecording() }
        window.onToggleLive = { [weak self] enabled in self?.toggleLive(enabled) }
        window.onOpenFolder = { [weak self] in self?.openFolder() }
        window.onShowRecordings = { [weak self] in self?.showRecordings() }
        window.onOpenAssistant = { AssistantLink.open() }
        window.onShowSetup = { [weak self] in self?.showSetup() }
        window.updateLivePreference(enabled: Config.liveTranscriptionEnabled())
        // The assistant's web service is the app's own child now, started
        // before any window can ask for it and stopped when the app quits.
        LocalServer.shared.start()
        releaseNotice.start()
        deliveryAttention.start()
        if Config.showWindowAtLaunch(), !SetupState.isPending {
            window.show()
            AssistantLink.open()
        }

        autoRecord.currentSession = { [weak self] in self?.session }
        autoRecord.startRecording = { [weak self] trigger, context in
            self?.startSession(trigger: trigger, context: context)
        }
        autoRecord.stopRecording = { [weak self] reason, elapsed in
            self?.stopSession(reason: reason, countdownElapsed: elapsed)
        }
        autoRecord.onCountdownChange = { [weak self] deadline in
            self?.window.updateStopCountdown(deadline)
        }
        workspaceObservers = Self.observeWorkspace(NSWorkspace.shared.notificationCenter, autoRecord: autoRecord)

        // Adopt anything a crash left behind *before* the queue scans, so a
        // rescued session is transcribed in the same pass as the clean ones.
        RecordingSession.recoverInterrupted(root: root)

        menuBar.updateAutoRecord(enabled: autoRecord.enabled, decision: nil)
        window.updateAutoRecord(enabled: autoRecord.enabled, decision: nil)

        // Runs for the life of the daemon, not just while recording: the menu
        // also shows what the auto-record loop is thinking, and a status line
        // that only updates during a recording is worse than none.
        ticker = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }

        Notifications.install { [weak self] folder in
            if let folder {
                NSWorkspace.shared.open(folder)
            } else {
                self?.showWindow()
            }
        } onRelease: { [weak self] version in
            self?.releaseNotice.installFromBanner(version: version)
        }

        awake = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiated, .suddenTerminationDisabled, .automaticTerminationDisabled],
            reason: "meetingcopilot watches for meetings and answers its command line")

        offerSetup()
        configWatch = ConfigWatch.observe { [weak self] in
            self?.session?.updateCallWindow()
            self?.window.updateLivePreference(enabled: Config.liveTranscriptionEnabled())
            self?.applyIconPreferences()
        }
        setupRequestObserver = SetupRequest.observe { [weak self] in self?.showSetup() }
        // `meeting-copilot` (the shell command) rings this to open the window.
        assistantRequestObserver = DistributedNotificationCenter.default().addObserver(
            forName: AssistantLink.request, object: nil, queue: .main
        ) { _ in MainActor.assumeIsolated { AssistantLink.open() } }
        activateObserver = SingleInstance.observe { [weak self] in self?.showWindow() }
        recordRequestObserver = RecordRequest.observe(live: { [weak self] in self?.liveSessionID }) { [weak self] action in
            self?.perform(action)
        }
        if SetupState.isPending {
            showSetup()
        } else {
            startAutomaticFeatures(requestCalendarAccess: true)
            recheckAfterInstall()
            if repairPermissions { showSetup() }
        }
    }

    /// Where meetingcopilot is visible: the menu bar, the Dock, both, or neither.
    ///
    /// Applied while running rather than at the next launch, which is the
    /// whole reason the two switches are safe to offer. Turning off the last
    /// icon leaves a program with nowhere to click, and someone who has just
    /// done it by accident should be able to see what happened and put it
    /// back in the window they are already standing in — not restart the
    /// program to find out.
    private func applyIconPreferences() {
        menuBar.setVisible(Config.menuBarIcon())

        let wanted: NSApplication.ActivationPolicy = Config.dockIcon() ? .regular : .accessory
        guard NSApp.activationPolicy() != wanted else { return }
        NSApp.setActivationPolicy(wanted)
        // Coming back to .regular hands the menu bar to whatever was in front
        // while meetingcopilot had no place in the switcher, so its own windows are
        // left in front of an application menu belonging to someone else.
        if wanted == .regular { NSApp.activate(ignoringOtherApps: true) }
    }

    /// Start the background behavior only after the first-run decision. The
    /// setup window owns its prompts; starting the calendar watcher behind it
    /// would make "Later" immediately raise the prompt it just postponed.
    private func startAutomaticFeatures(requestCalendarAccess: Bool) {
        guard !automaticFeaturesStarted else { return }
        automaticFeaturesStarted = true

        let launchSweep = Task { [transcription, root] in
            // A downloaded model becomes the choice by itself; when no
            // model's language is known offline yet, discovery reads the
            // model cards and finishes the choice (owner decision
            // 2026-10-21, no prompt).
            if case .needsChoice = Config.speechRecognition(),
               STTChoice.stored(in: Config.current()) == nil,
               !LocalSTTModel.installed.isEmpty {
                _ = await STTCatalog.options(refresh: false)
            }
            await transcription.setStatusHandler { status in
                Task { @MainActor [weak self] in
                    self?.showTranscription(status)
                }
            }
            await transcription.resumePending(root: root)
            // After the queue, not before: a session that transcribes in this
            // pass gets named and summarized by the coordinator itself, and
            // the sweep is only for what was left over from earlier runs.
            await PostProcessor.sweep(root: root)
        }

        // The launch sweep may have run before the assistant wrote its port file.
        LocalServer.shared.onEveryReady { [root] in
            Task {
                await launchSweep.value
                await PostProcessor.sweep(root: root)
            }
        }

        // A backlog deferred for want of a model is only half-solved by
        // recording the fact — something has to come back for it when the
        // network does.
        let monitor = NetworkMonitor { [root, transcription] in
            Task {
                await transcription.resumePending(root: root)
                await PostProcessor.sweep(root: root)
            }
        }
        monitor.start()
        network = monitor

        autoRecord.enabled = Config.autoRecord().enabled
        let shouldStart = autoRecord.enabled
        var start: (() -> Void)?
        if shouldStart { start = { [weak self] in self?.autoRecord.start() } }
        Self.beginWatching(startAutoRecord: start) { [weak self] in
            await self?.calendar?.requestAccess(allowPrompt: requestCalendarAccess)
        }
        menuBar.updateAutoRecord(enabled: autoRecord.enabled, decision: nil)
        window.updateAutoRecord(enabled: autoRecord.enabled, decision: nil)
    }

    /// The first launch of a new install re-checks the grants a reinstall can
    /// reset: the microphone, and the system-audio tone test. A failure opens
    /// setup on the failing row. Runs beside auto-record, never before it
    /// (MEETONTRACK-189 P1-5).
    private func recheckAfterInstall() {
        guard let build = SetupState.currentBuild, SetupState.checkedBuild() != build else { return }
        SetupState.forgetSystemAudioHeard()
        Task { @MainActor [weak self] in
            // A tone during a call would be heard by everyone on it, and be
            // recorded; the next launch checks instead.
            guard let self, !self.isRecording else { return }
            let microphone = await CaptureStart.blocking { SetupPermissions.microphone() }
            guard !self.isRecording else { return }
            let systemAudio = await SetupPermissions.testSystemAudio()
            SetupState.rememberCheckedBuild(build)
            let failing = SetupState.afterInstallFailures(microphone: microphone, systemAudio: systemAudio)
            guard !failing.isEmpty else { return }
            FileHandle.standardError.write(Data(
                "after install: \(failing.joined(separator: ", ")) not working, opening setup\n".utf8))
            self.showSetup()
        }
    }

    /// Auto-record first, the calendar prompt second. After a reinstall the
    /// calendar grant is "not asked yet", and the system prompt waits for an
    /// answer for as long as nobody gives one; a call that starts meanwhile
    /// must still be recorded (MEETONTRACK-189 P0-3). The calendar trigger
    /// already tolerates "not authorized yet".
    static func beginWatching(
        startAutoRecord: (() -> Void)?,
        requestCalendarAccess: (@MainActor () async -> Void)?
    ) {
        startAutoRecord?()
        if let requestCalendarAccess { Task { @MainActor in await requestCalendarAccess() } }
    }

    static func observeWorkspace(_ center: NotificationCenter, autoRecord: AutoRecordController) -> [NSObjectProtocol] {
        let applicationKey = NSWorkspace.applicationUserInfoKey
        return [
            // willSleep allows up to 30 seconds in the handler. Don't dispatch file closure to a later task.
            center.addObserver(forName: NSWorkspace.willSleepNotification, object: nil, queue: .main) {
                [weak autoRecord] _ in MainActor.assumeIsolated { autoRecord?.willSleep() }
            },
            center.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) {
                [weak autoRecord] _ in MainActor.assumeIsolated { autoRecord?.didWake() }
            },
            center.addObserver(forName: NSWorkspace.didTerminateApplicationNotification, object: nil, queue: .main) {
                [weak autoRecord] note in
                guard let app = note.userInfo?[applicationKey] as? NSRunningApplication,
                      let id = app.bundleIdentifier else { return }
                MainActor.assumeIsolated { autoRecord?.applicationTerminated(id) }
            },
        ]
    }

    /// Start or stop by signal — `kill -USR1 $(pgrep -x meetingcopilot)` — so a hotkey
    /// tool can drive recording without going through the menu.
    func toggleRecording() { toggle() }

    func checkForUpdates() { updates.checkForUpdates() }

    /// Stop any live session cleanly (finalizing files) and exit.
    func shutdown() {
        finishForTermination()
        NSApp.terminate(nil)
    }

    /// Close a live recording without exiting — the half of shutdown that has
    /// to happen when the quit came from ⌘Q or the Dock rather than from us.
    /// Idempotent: stopSession does nothing without a session.
    func finishForTermination() {
        for observer in workspaceObservers { NSWorkspace.shared.notificationCenter.removeObserver(observer) }
        workspaceObservers.removeAll()
        autoRecord.stop()
        stopSession(reason: "app-quit")
        LocalServer.shared.stop()
        CallWindowMonitor.finishForTermination()
    }

    /// What `meetingcopilot record` asks for. Asking to start what is already running,
    /// or to stop what isn't, is not an error — it is the state the caller
    /// wanted, and scripts should be able to say it twice.
    private func perform(_ action: RecordRequest.Action) {
        switch action {
        case .start where !isRecording: toggle()
        case .stop where isRecording: toggle()
        case .toggle: toggle()
        case .pause, .resume, .relisten:
            guard let session else { return }
            if action == .pause { autoRecord.notePause() }
            for effect in RecordRequest.effects(of: action, paused: session.isPaused) {
                switch effect {
                case .pause: setPaused(session, true)
                case .unpause: setPaused(session, false)
                // Recognition is independent of durable capture: rebuilding its
                // epoch must not stop/recreate the audio files or meeting ID.
                case .relisten: toggleLive(true)
                }
            }
            tick()
        case .start, .stop: break
        }
    }

    /// Pause or unpause the capture, and say so in the live file the server reads.
    private func setPaused(_ session: RecordingSession, _ paused: Bool) {
        if paused { session.pause() } else { session.resume() }
        Task { [liveTranscription] in await liveTranscription.setCapturePaused(paused) }
    }

    private func toggle() {
        if !isRecording {
            autoRecord.noteManualStart()
            manualStart = Task {
                let mic = await MicActivityMonitor.sample(Config.autoRecord())
                guard !Task.isCancelled else { return }
                manualStart = nil
                let context = MeetingContext(meeting: calendar?.bestMatch(for: Date()), mic: mic)
                startSession(trigger: .manual, context: context)
            }
        } else {
            autoRecord.noteManualStop()
            stopSession(reason: "manual")
        }
    }

    private func togglePause() {
        guard let session else { return }
        setPaused(session, !session.isPaused)
        tick()
    }

    private func toggleAutoRecord() {
        autoRecord.enabled.toggle()
        if autoRecord.enabled { autoRecord.start() } else { autoRecord.stop() }
        let decision = autoRecord.enabled ? autoRecord.lastDecision : nil
        menuBar.updateAutoRecord(enabled: autoRecord.enabled, decision: decision)
        window.updateAutoRecord(enabled: autoRecord.enabled, decision: decision)
    }

    private func toggleLive(_ enabled: Bool) {
        Config.update(
            path: ["live_transcription", "enabled"], value: enabled ? true : nil)
        guard let session else { return }

        // Close the old epoch synchronously. Any partial result already in
        // flight is rejected by the coordinator's epoch check.
        session.installLiveAudioSinks(mic: nil, system: nil)
        Task { [liveTranscription] in
            await liveTranscription.setEnabled(enabled)
        }
    }

    private func startSession(trigger: RecordingSession.Trigger, context: MeetingContext) {
        guard !isRecording else {
            if trigger != .manual { autoRecord.noteStartFailure() }
            return
        }
        let newSession: RecordingSession
        do {
            newSession = try RecordingSession(root: root, context: context, trigger: trigger)
        } catch {
            startFailed(trigger, detail: error.localizedDescription)
            return
        }
        // Reserve the session before yielding so Stop can cancel it and a second Start is inert.
        session = newSession
        Task {
            guard session === newSession else { return }
            let microphone = await newSession.start()
            guard session === newSession else { return }
            if !newSession.systemRunning || !newSession.hasAudio { SetupState.forgetSystemAudioHeard() }
            guard newSession.hasAudio else {
                stopSession(reason: "start-failed")
                startFailed(trigger, detail: CaptureStart.noAudio)
                return
            }
            recordingStarted(newSession, microphone: microphone)
        }
    }

    private func startFailed(_ trigger: RecordingSession.Trigger, detail: String) {
        FileHandle.standardError.write(Data("recording start failed: \(detail)\n".utf8))
        if trigger != .manual, !autoRecord.noteStartFailure() { return }
        window.showStartFailure(detail)
        window.bringToFront()
        notifyUser(
            title: localised("MeetOnTrack — recording failed", "MeetOnTrack — не удалось начать запись"),
            body: detail)
    }

    private func recordingStarted(_ newSession: RecordingSession, microphone: RecordingSession.MicStart) {
        let context = newSession.context
        let trigger = newSession.trigger
        FileHandle.standardError.write(Data(
            "● recording (\(trigger.rawValue)) → \(newSession.dir.path)\n".utf8
        ))
        if trigger != .manual {
            notifyUser(
                title: localised(
                    "MeetOnTrack — recording started",
                    "MeetOnTrack — запись началась"),
                body: context.folderSuffix ?? newSession.dir.lastPathComponent,
                opening: newSession.dir
            )
        }

        recordingActivity = ProcessInfo.processInfo.beginActivity(
            options: [.userInitiated, .idleSystemSleepDisabled],
            reason: "meetingcopilot is recording a meeting")

        let liveEnabled = Config.liveTranscriptionEnabled()
        let liveExportContext = LiveTranscriptExporter.Context(
            meetingID: UUID().uuidString,
            title: context.title ?? context.folderSuffix ?? newSession.dir.lastPathComponent,
            startedAt: newSession.startedAt,
            remoteAttendees: context.remoteAttendees,
            meetingLink: context.link,
            oneToOneRemoteSpeaker: context.oneToOneRemoteSpeaker,
            recordingDirectory: newSession.dir.path
        )
        liveSessionID = liveExportContext.meetingID
        newSession.callWindow.begin(families: context.appFamilies, enabled: Config.readCallWindow() && !newSession.isPaused)
        let liveBegan = Task { [weak self, liveTranscription, liveTranscriptExporter] in
            await liveTranscription.beginRecording(
                enabled: liveEnabled,
                update: { [weak self] snapshot in
                    Task { @MainActor in
                        var live = snapshot
                        if liveExportContext.oneToOneRemoteSpeaker == nil {
                            live.windowTurns = newSession.callWindow.speakers.turns
                        }
                        self?.showLive(live)
                        await liveTranscriptExporter.publish(live, context: liveExportContext)
                    }
                },
                // The sinks arrive when the live model starts consuming, which is
                // several seconds after the recording began. Only the session
                // that asked for them may have them.
                attach: { [weak self] sinks in
                    Task { @MainActor in
                        guard let self, self.session === newSession else { return }
                        newSession.installLiveAudioSinks(
                            mic: sinks?.mic, system: sinks?.system)
                    }
                }
            )
        }

        present(newSession.isPaused ? .paused : .recording,
                elapsed: Self.format(Date().timeIntervalSince(newSession.startedAt)))

        // The far end never heard while you talk: a live capture warning (Call
        // and Home show it), and one banner that opens the System Audio pane
        // (MEETONTRACK-189 P0-2). It closes if the far end is heard after all.
        let sessionStarted = newSession.startedAt
        newSession.onFarEndProblem = { [weak self, weak newSession, liveTranscription] problem in
            Task {
                await liveBegan.value
                if let problem {
                    await liveTranscription.noteCaptureWarning(
                        reason: "system-audio-lost", cause: problem.rawValue,
                        since: sessionStarted)
                } else {
                    await liveTranscription.endCaptureWarning(reason: "system-audio-lost")
                }
            }
            if problem != nil { Notifications.farEndNotRecorded() }
            Task { @MainActor in
                guard let self, let newSession, self.session === newSession else { return }
                self.setCaptureAttention("far-end", problem == nil ? nil : localised(
                    "The other side is not being recorded", "Собеседник не записывается"))
            }
        }

        newSession.onMicrophoneAdopted = { [weak self, weak newSession, liveTranscription] in
            Task { @MainActor in
                guard let self, let newSession, self.session === newSession else { return }
                await liveTranscription.endCaptureWarning(reason: "microphone-not-started")
                self.setCaptureAttention("microphone", nil)
            }
        }

        if !newSession.systemRunning { newSession.noticeFarEndProblem(now: Date()) }
        if trigger != .manual { autoRecord.noteMicrophoneStart(microphone) }
        guard microphone != .started, !newSession.microphoneRunning else { return }
        Task { [weak self, liveTranscription] in
            let result = microphone
            FileHandle.standardError.write(Data(
                "mic: \(RecordingSession.describe(result)) — recording the far end only\n".utf8))
            // After the live state is reset for this session, or the reset
            // would wipe the warning.
            await liveBegan.value
            // Checked before the warning: a later recording must not inherit
            // it, and a start adopted late has already recovered.
            guard let self, self.session === newSession, !newSession.microphoneRunning else { return }
            await liveTranscription.noteCaptureWarning(reason: "microphone-not-started")
            guard self.session === newSession, !newSession.microphoneRunning else { return }
            self.setCaptureAttention("microphone", localised(
                "Your microphone is not being recorded", "Ваш микрофон не записывается"))
            if result == .denied {
                if trigger == .manual { Notifications.microphoneMissing() }
            } else {
                Notifications.microphoneFailed()
            }
        }
    }

    private func stopSession(reason: String = "manual", countdownElapsed: TimeInterval = 0) {
        manualStart?.cancel()
        manualStart = nil
        if let recordingActivity {
            ProcessInfo.processInfo.endActivity(recordingActivity)
            self.recordingActivity = nil
        }
        guard let session else { return }
        session.installLiveAudioSinks(mic: nil, system: nil)
        let saved = session.stop(reason: reason, meetingID: liveSessionID, countdownElapsed: countdownElapsed)
        let duration = Date().timeIntervalSince(session.startedAt)
        FileHandle.standardError.write(Data(
            "○ stopped (\(reason)) · \(Self.format(duration)) · \(session.dir.path)\n".utf8
        ))
        self.session = nil
        liveSessionID = nil
        captureLines = [:]
        refreshAttention()
        present(.idle, elapsed: nil)
        // If Sparkle was told to wait for this recording, it has waited.
        updates.recordingDidFinish()
        guard saved else { return }

        // A mic that opened for a few seconds was never a meeting. Throwing
        // these away is what keeps the recordings folder worth opening — but
        // only ever for recordings we started ourselves, and only when the
        // recording ended because the meeting did. The rule itself lives on
        // AutoRecordController, which is the type that knows how long each
        // way of ending waits before it fires; what is left of the recording
        // once that wait is taken out is what gets compared.
        let settings = Config.autoRecord()
        if AutoRecordController.shouldDiscard(
            trigger: session.trigger, reason: reason, duration: duration, settings: settings,
            countdownElapsed: countdownElapsed) {
            let meeting = duration
                - (AutoRecordController.trailingQuiet(
                    for: reason, settings: settings, countdownElapsed: countdownElapsed) ?? 0)
            FileHandle.standardError.write(Data(
                ("discarded \(session.dir.lastPathComponent): \(Int(meeting))s of meeting in "
                    + "\(Int(duration))s of recording is under the \(Int(settings.minDuration))s "
                    + "minimum for an automatic recording\n").utf8
            ))
            session.discard()
            Task { [liveTranscription] in await liveTranscription.finishRecording() }
            return
        }

        let dir = session.dir
        Task { [liveTranscription, transcription, autoRecord] in
            // Drop the large streaming model before Parakeet begins its final,
            // canonical pass so the two heavyweight ASR pipelines don't
            // compete for memory or the Neural Engine.
            await liveTranscription.finishRecording()
            if reason == "system-sleep" { await autoRecord.waitUntilAwake() }
            await transcription.enqueue(dir)
        }
    }

    /// What the menu and the window say while a recording is being
    /// transcribed. A static function rather than a few lines inside the
    /// method that shows it, because two surfaces say it and because a
    /// sentence nothing can call is a sentence nothing can check.
    static func transcriptionLine(for status: TranscriptionCoordinator.Status) -> String? {
        switch status {
        case .idle:
            return nil
        case .transcribing(let name, let queued):
            return queued > 0
                ? localised("transcribing \(name) · \(queued) queued",
                            "расшифровываю \(name) · в очереди \(queued)")
                : localised("transcribing \(name)", "расшифровываю \(name)")
        case .failed(let name):
            return localised("transcription failed · \(name)",
                             "не удалось расшифровать · \(name)")
        }
    }

    private func showTranscription(_ status: TranscriptionCoordinator.Status) {
        let text = Self.transcriptionLine(for: status)
        menuBar.updateTranscription(text)
        window.updateTranscription(text)
    }

    private func showLive(_ snapshot: LiveTranscriptionCoordinator.Snapshot) {
        window.updateLive(snapshot)
        session?.noteLiveMicSpeech(snapshot.lastMicSpeechMark)
        if snapshot.status.shouldDetachAudioSinks {
            // The coordinator has closed its queues; detach here as well so
            // the real-time recorders stop making now-unused buffer copies.
            session?.installLiveAudioSinks(mic: nil, system: nil)
        }
    }

    /// Bring the status window up — from the menu, a notification, or a
    /// second launch of an already-running meetingcopilot. All three are someone
    /// asking for the window this second, so it comes forward rather than
    /// waiting behind whatever they were looking at.
    func showWindow() { window.bringToFront() }

    /// Settings, from either menu. Activating first because a click on the
    /// status item doesn't bring the app forward, and a settings window you
    /// have to click again before you can type in it is a small insult.
    func showSettings() {
        NSApp.activate(ignoringOtherApps: true)
        settings.show()
    }

    /// About, from either menu. Activating for the same reason Settings
    /// does: a click on the status item does not bring the app forward, and a
    /// window that opens behind the one you were reading is a window you have
    /// to go looking for.
    func showAbout() {
        NSApp.activate(ignoringOtherApps: true)
        aboutWindow.show()
    }

    /// First-run setup: opened by the first launch, by the menu item while
    /// that is still there, and by `meetingcopilot setup` at any time.
    ///
    /// The command resets the marker before it rings, which is what makes it
    /// the way back to the wizard on a machine that has been through setup —
    /// so the menus are asked again here, and the item is on offer for as
    /// long as the first run is unfinished.
    func showSetup() {
        NSApp.activate(ignoringOtherApps: true)
        offerSetup()
        setupWindow.show()
    }

    /// Offer the wizard in both menus, or in neither.
    ///
    /// It is offered while there is a first run to finish. After that the
    /// item is a door to a window whose job is over: the form inside it lives
    /// in Settings for good, and what the wizard adds — the order the grants
    /// have to happen in, and the line saying what is still outstanding — has
    /// been answered by then. `meetingcopilot setup` is the way back, and README says
    /// so where the menu used to.
    private func offerSetup() {
        let available = SetupState.isPending
        menuBar.setupAvailable(available)
        onSetupAvailable?(available)
    }

    /// The Dock icon: show the window, or put it away if meetingcopilot was already in
    /// front and it's sitting there.
    func toggleWindow(alreadyActive: Bool) {
        if alreadyActive, window.isVisible {
            window.hide()
        } else {
            window.show()
        }
    }

    /// Reflect state everywhere it's shown at once, so the three surfaces can
    /// never disagree about whether something is being recorded.
    private func present(_ state: MenuBarController.State, elapsed: String?) {
        menuBar.update(state: state, elapsed: elapsed)
        window.update(state: state, elapsed: elapsed)
        // The Dock tile is the one indicator nothing can hide or crowd out.
        NSApp.applicationIconImage = BrandIcon.image(
            size: 512,
            color: BrandIcon.color(recording: state != .idle, paused: state == .paused)
        )
        NSApp.dockTile.badgeLabel = state == .idle ? nil : elapsed
    }

    private func tick() {
        if let deadline = autoRecord.countdown.pending?.deadline {
            // Recheck the evidence at expiry even if the five-second timer ran a little early.
            if deadline <= Date() { autoRecord.tick() }
            else { window.updateStopCountdown(deadline) }
        }
        let decision = autoRecord.enabled ? autoRecord.lastDecision : nil
        menuBar.updateAutoRecord(enabled: autoRecord.enabled, decision: decision)
        window.updateAutoRecord(enabled: autoRecord.enabled, decision: decision)
        resumeAfterConfigChange()
        guard let session, session.hasAudio else { return }
        present(
            session.isPaused ? .paused : .recording,
            elapsed: Self.format(Date().timeIntervalSince(session.startedAt))
        )
    }

    /// A new speech choice, or the chosen model finishing its download, may
    /// be what deferred sessions were waiting for. Retrying on those changes,
    /// not on a timer, keeps a session deferred for want of the network from
    /// being uploaded again every few seconds.
    private func resumeAfterConfigChange() {
        guard automaticFeaturesStarted else { return }
        let modified = Self.configModified()
        let changed = modified != configChangedAt
        if changed { session?.updateCallWindow() }
        // A changed choice restarts the readiness watch from its own state.
        guard changed || Date().timeIntervalSince(speechCheckedAt) >= 10 else { return }
        speechCheckedAt = Date()
        let ready: Bool
        if case .ready = Config.speechRecognition() { ready = true } else { ready = false }
        let becameReady = ready && !speechReady
        speechReady = ready
        guard changed || becameReady else { return }
        configChangedAt = modified
        Task { [transcription, root] in await transcription.resumePending(root: root) }
    }

    private static func configModified() -> Date? {
        (try? Config.path.resourceValues(forKeys: [.contentModificationDateKey]))?.contentModificationDate
    }

    private func openFolder() {
        try? FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        NSWorkspace.shared.open(root)
    }

    private func showRecordings() {
        // A session put back in the queue should start transcribing now, not
        // at the next launch — the person asking for it is watching.
        recordings.onRetranscribe = { [transcription, root] _ in
            Task { await transcription.resumePending(root: root) }
        }
        NSApp.activate(ignoringOtherApps: true)
        recordings.show()
    }

    /// The elapsed time as the status window shows it. Not private and not
    /// isolated because `meetingcopilot doctor` prints the same number from a command
    /// that never touches AppKit, and one shape for it is the point.
    nonisolated static func format(_ interval: TimeInterval) -> String {
        let total = Int(interval)
        let h = total / 3600, m = (total % 3600) / 60, s = total % 60
        return h > 0
            ? String(format: "%d:%02d:%02d", h, m, s)
            : String(format: "%d:%02d", m, s)
    }
}
