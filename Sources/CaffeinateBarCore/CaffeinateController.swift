import Foundation

/// Abstraction over a running `caffeinate` child process.
public protocol CaffeinateProcessHandle: AnyObject {
    var isRunning: Bool { get }
    var onTermination: (@Sendable () -> Void)? { get set }
    func terminate()
}

/// Abstraction for launching `/usr/bin/caffeinate`.
public protocol CaffeinateProcessLaunching {
    func launch(arguments: [String]) throws -> CaffeinateProcessHandle
}

private final class SystemProcessHandle: CaffeinateProcessHandle, @unchecked Sendable {
    private let process: Process
    var onTermination: (@Sendable () -> Void)? {
        didSet {
            let callback = onTermination
            process.terminationHandler = { _ in
                callback?()
            }
        }
    }

    init(process: Process) {
        self.process = process
    }

    var isRunning: Bool {
        process.isRunning
    }

    func terminate() {
        if process.isRunning {
            process.terminate()
        }
    }
}

/// Launches the real `/usr/bin/caffeinate` binary.
public struct SystemCaffeinateLauncher: CaffeinateProcessLaunching {
    public static let executablePath = "/usr/bin/caffeinate"

    public init() {}

    public func launch(arguments: [String]) throws -> CaffeinateProcessHandle {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: Self.executablePath)
        process.arguments = arguments
        process.standardOutput = FileHandle.nullDevice
        process.standardError = FileHandle.nullDevice
        try process.run()
        return SystemProcessHandle(process: process)
    }
}

/// Manages `caffeinate` lifecycle, assertion flags, and optional countdown timers.
@MainActor
public final class CaffeinateController {
    private let launcher: CaffeinateProcessLaunching
    private let preferences: CaffeinatePreferences
    private let watchPID: Int32

    private var activeHandle: CaffeinateProcessHandle?
    private var countdownTimer: Timer?
    private var sessionToken: UUID?

    public private(set) var isActive: Bool = false
    public private(set) var remainingSeconds: Int?
    public private(set) var flags: CaffeinateFlags
    public private(set) var selectedPreset: TimerPreset
    public private(set) var lastError: String?

    public var onStateChanged: (() -> Void)?

    public init(
        launcher: CaffeinateProcessLaunching = SystemCaffeinateLauncher(),
        preferences: CaffeinatePreferences = CaffeinatePreferences(),
        watchPID: Int32 = ProcessInfo.processInfo.processIdentifier
    ) {
        self.launcher = launcher
        self.preferences = preferences
        self.watchPID = watchPID
        self.flags = preferences.flags
        self.selectedPreset = preferences.preset
    }

    public var activeCommandDescription: String {
        "caffeinate \(flags.flagArgument)"
    }

    public func activate(preset: TimerPreset? = nil) {
        let targetPreset = preset ?? selectedPreset
        selectedPreset = targetPreset
        preferences.preset = targetPreset
        startSession(durationSeconds: targetPreset.durationSeconds)
    }

    public func deactivate() {
        sessionToken = nil
        countdownTimer?.invalidate()
        countdownTimer = nil
        remainingSeconds = nil
        if let handle = activeHandle {
            activeHandle = nil
            handle.onTermination = nil
            handle.terminate()
        }
        isActive = false
        lastError = nil
        onStateChanged?()
    }

    public func toggle() {
        if isActive {
            deactivate()
        } else {
            activate()
        }
    }

    public func updateFlags(_ newFlags: CaffeinateFlags) {
        guard newFlags != flags else { return }
        flags = newFlags
        preferences.flags = newFlags
        if isActive {
            startSession(durationSeconds: remainingSeconds)
        } else {
            onStateChanged?()
        }
    }

    private func startSession(durationSeconds: Int?) {
        // Tear down any previous child cleanly before starting a fresh one.
        countdownTimer?.invalidate()
        countdownTimer = nil
        if let existing = activeHandle {
            activeHandle = nil
            existing.onTermination = nil
            existing.terminate()
        }

        let token = UUID()
        sessionToken = token
        let args = flags.buildArguments(watchPID: watchPID, timeoutSeconds: durationSeconds)

        do {
            let handle = try launcher.launch(arguments: args)
            handle.onTermination = { [weak self] in
                Task { @MainActor [weak self] in
                    self?.handleProcessTermination(for: token)
                }
            }
            activeHandle = handle
            isActive = true
            remainingSeconds = durationSeconds
            lastError = nil

            if durationSeconds != nil {
                startCountdown(for: token)
            }
            onStateChanged?()
        } catch {
            sessionToken = nil
            activeHandle = nil
            isActive = false
            remainingSeconds = nil
            lastError = error.localizedDescription
            onStateChanged?()
        }
    }

    private func startCountdown(for token: UUID) {
        let timer = Timer(timeInterval: 1.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self, self.sessionToken == token, let remaining = self.remainingSeconds else {
                    return
                }
                if remaining <= 1 {
                    self.deactivate()
                } else {
                    self.remainingSeconds = remaining - 1
                    self.onStateChanged?()
                }
            }
        }
        RunLoop.main.add(timer, forMode: .common)
        countdownTimer = timer
    }

    private func handleProcessTermination(for token: UUID) {
        guard sessionToken == token else { return }
        sessionToken = nil
        countdownTimer?.invalidate()
        countdownTimer = nil
        activeHandle = nil
        isActive = false
        remainingSeconds = nil
        onStateChanged?()
    }
}
