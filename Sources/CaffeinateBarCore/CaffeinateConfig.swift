import Foundation

/// Assertion flags passed to `/usr/bin/caffeinate`.
public struct CaffeinateFlags: Equatable, Sendable, Codable {
    public var preventDisplaySleep: Bool
    public var preventIdleSystemSleep: Bool
    public var preventDiskSleep: Bool
    public var preventACSystemSleep: Bool

    public static let `default` = CaffeinateFlags(
        preventDisplaySleep: true,
        preventIdleSystemSleep: true,
        preventDiskSleep: true,
        preventACSystemSleep: true
    )

    public init(
        preventDisplaySleep: Bool,
        preventIdleSystemSleep: Bool,
        preventDiskSleep: Bool,
        preventACSystemSleep: Bool
    ) {
        self.preventDisplaySleep = preventDisplaySleep
        self.preventIdleSystemSleep = preventIdleSystemSleep
        self.preventDiskSleep = preventDiskSleep
        self.preventACSystemSleep = preventACSystemSleep
    }

    /// Compact flag string such as `"-dims"`. Falls back to `"-i"` if all flags are off.
    public var flagArgument: String {
        var chars = ""
        if preventDisplaySleep { chars.append("d") }
        if preventIdleSystemSleep { chars.append("i") }
        if preventDiskSleep { chars.append("m") }
        if preventACSystemSleep { chars.append("s") }
        if chars.isEmpty {
            chars = "i"
        }
        return "-" + chars
    }

    public var enabledCount: Int {
        [
            preventDisplaySleep,
            preventIdleSystemSleep,
            preventDiskSleep,
            preventACSystemSleep,
        ].filter { $0 }.count
    }

    /// Builds CLI arguments for `/usr/bin/caffeinate`.
    public func buildArguments(watchPID: Int32, timeoutSeconds: Int? = nil) -> [String] {
        var args = [flagArgument]
        if let timeoutSeconds, timeoutSeconds > 0 {
            args.append(contentsOf: ["-t", String(timeoutSeconds)])
        }
        args.append(contentsOf: ["-w", String(watchPID)])
        return args
    }
}

/// Supported keep-awake durations.
public enum TimerPreset: Equatable, Hashable, Sendable, CaseIterable {
    case indefinite
    case minutes15
    case minutes30
    case hours1
    case hours2
    case hours4

    public var durationSeconds: Int? {
        switch self {
        case .indefinite: return nil
        case .minutes15: return 15 * 60
        case .minutes30: return 30 * 60
        case .hours1: return 60 * 60
        case .hours2: return 2 * 60 * 60
        case .hours4: return 4 * 60 * 60
        }
    }

    public var title: String {
        switch self {
        case .indefinite: return "Indefinite"
        case .minutes15: return "15 Minutes"
        case .minutes30: return "30 Minutes"
        case .hours1: return "1 Hour"
        case .hours2: return "2 Hours"
        case .hours4: return "4 Hours"
        }
    }

    public var storageKey: String {
        switch self {
        case .indefinite: return "indefinite"
        case .minutes15: return "15m"
        case .minutes30: return "30m"
        case .hours1: return "1h"
        case .hours2: return "2h"
        case .hours4: return "4h"
        }
    }

    public init(storageKey: String?) {
        self = Self.allCases.first { $0.storageKey == storageKey } ?? .indefinite
    }
}

/// Formats remaining seconds for menu bar and status display.
public func formatRemainingTime(_ totalSeconds: Int) -> String {
    let clamped = max(0, totalSeconds)
    let hours = clamped / 3600
    let minutes = (clamped % 3600) / 60
    let seconds = clamped % 60
    if hours > 0 {
        return String(format: "%d:%02d:%02d", hours, minutes, seconds)
    }
    return String(format: "%02d:%02d", minutes, seconds)
}

/// Compact countdown string suitable for the menu bar item.
public func formatCompactTime(_ totalSeconds: Int) -> String {
    let clamped = max(0, totalSeconds)
    let hours = clamped / 3600
    let minutes = (clamped % 3600) / 60
    if hours > 0 {
        return minutes > 0 ? "\(hours)h\(minutes)m" : "\(hours)h"
    }
    if minutes > 0 {
        return "\(minutes)m"
    }
    return "\(clamped)s"
}

/// Persistent preferences backed by `UserDefaults`.
public final class CaffeinatePreferences: @unchecked Sendable {
    private enum Keys {
        static let flags = "caffeinate.flags"
        static let preset = "caffeinate.preset"
        static let activateOnLaunch = "caffeinate.activateOnLaunch"
    }

    private let defaults: UserDefaults

    public init(defaults: UserDefaults = .standard) {
        self.defaults = defaults
    }

    public var flags: CaffeinateFlags {
        get {
            guard let data = defaults.data(forKey: Keys.flags),
                  let decoded = try? JSONDecoder().decode(CaffeinateFlags.self, from: data) else {
                return .default
            }
            return decoded
        }
        set {
            if let encoded = try? JSONEncoder().encode(newValue) {
                defaults.set(encoded, forKey: Keys.flags)
            }
        }
    }

    public var preset: TimerPreset {
        get { TimerPreset(storageKey: defaults.string(forKey: Keys.preset)) }
        set { defaults.set(newValue.storageKey, forKey: Keys.preset) }
    }

    public var activateOnLaunch: Bool {
        get {
            if defaults.object(forKey: Keys.activateOnLaunch) == nil {
                return true
            }
            return defaults.bool(forKey: Keys.activateOnLaunch)
        }
        set { defaults.set(newValue, forKey: Keys.activateOnLaunch) }
    }
}
