import XCTest
@testable import CaffeinateBarCore

private final class MockProcessHandle: CaffeinateProcessHandle {
    var isRunning: Bool = true
    var onTermination: (@Sendable () -> Void)?
    private(set) var terminateCount: Int = 0

    func terminate() {
        guard isRunning else { return }
        isRunning = false
        terminateCount += 1
    }

    func simulateUnexpectedExit() {
        isRunning = false
        onTermination?()
    }
}

private final class MockLauncher: CaffeinateProcessLaunching {
    struct LaunchError: Error, LocalizedError {
        var errorDescription: String? { "Mock launch failure" }
    }

    var shouldThrow = false
    private(set) var launchedArguments: [[String]] = []
    private(set) var handles: [MockProcessHandle] = []

    func launch(arguments: [String]) throws -> CaffeinateProcessHandle {
        if shouldThrow {
            throw LaunchError()
        }
        launchedArguments.append(arguments)
        let handle = MockProcessHandle()
        handles.append(handle)
        return handle
    }
}

final class CaffeinateBarCoreTests: XCTestCase {
    func testFlagArgumentAndFallback() {
        let defaultFlags = CaffeinateFlags.default
        XCTAssertEqual(defaultFlags.flagArgument, "-dims")
        XCTAssertEqual(defaultFlags.enabledCount, 4)

        let empty = CaffeinateFlags(
            preventDisplaySleep: false,
            preventIdleSystemSleep: false,
            preventDiskSleep: false,
            preventACSystemSleep: false
        )
        XCTAssertEqual(empty.flagArgument, "-i")
        XCTAssertEqual(empty.enabledCount, 0)

        let custom = CaffeinateFlags(
            preventDisplaySleep: true,
            preventIdleSystemSleep: true,
            preventDiskSleep: false,
            preventACSystemSleep: false
        )
        XCTAssertEqual(custom.flagArgument, "-di")
        XCTAssertEqual(custom.buildArguments(watchPID: 4242), ["-di", "-w", "4242"])
        XCTAssertEqual(custom.buildArguments(watchPID: 4242, timeoutSeconds: 900), ["-di", "-t", "900", "-w", "4242"])
    }

    func testTimeFormatting() {
        XCTAssertEqual(formatRemainingTime(0), "00:00")
        XCTAssertEqual(formatRemainingTime(95), "01:35")
        XCTAssertEqual(formatRemainingTime(3665), "1:01:05")
        XCTAssertEqual(formatCompactTime(45), "45s")
        XCTAssertEqual(formatCompactTime(900), "15m")
        XCTAssertEqual(formatCompactTime(5400), "1h30m")
    }

    func testPreferencesPersistence() {
        let suiteName = "CaffeinateBarCoreTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let prefs = CaffeinatePreferences(defaults: defaults)
        XCTAssertEqual(prefs.flags, .default)
        XCTAssertEqual(prefs.preset, .indefinite)
        XCTAssertTrue(prefs.activateOnLaunch)

        let updatedFlags = CaffeinateFlags(
            preventDisplaySleep: true,
            preventIdleSystemSleep: true,
            preventDiskSleep: false,
            preventACSystemSleep: true
        )
        prefs.flags = updatedFlags
        prefs.preset = .hours2
        prefs.activateOnLaunch = false

        let reloaded = CaffeinatePreferences(defaults: defaults)
        XCTAssertEqual(reloaded.flags, updatedFlags)
        XCTAssertEqual(reloaded.preset, .hours2)
        XCTAssertFalse(reloaded.activateOnLaunch)
    }

    @MainActor
    func testControllerLifecycleAndFlagUpdates() {
        let suiteName = "CaffeinateBarCoreTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let prefs = CaffeinatePreferences(defaults: defaults)
        let launcher = MockLauncher()
        let controller = CaffeinateController(launcher: launcher, preferences: prefs, watchPID: 777)

        XCTAssertFalse(controller.isActive)
        XCTAssertNil(controller.remainingSeconds)

        controller.activate(preset: .minutes30)
        XCTAssertTrue(controller.isActive)
        XCTAssertEqual(controller.remainingSeconds, 1800)
        XCTAssertEqual(launcher.launchedArguments, [["-dims", "-t", "1800", "-w", "777"]])

        let nextFlags = CaffeinateFlags(
            preventDisplaySleep: false,
            preventIdleSystemSleep: true,
            preventDiskSleep: true,
            preventACSystemSleep: false
        )
        controller.updateFlags(nextFlags)
        XCTAssertEqual(launcher.handles[0].terminateCount, 1)
        XCTAssertEqual(launcher.launchedArguments.count, 2)
        XCTAssertEqual(launcher.launchedArguments[1], ["-im", "-t", "1800", "-w", "777"])

        controller.toggle()
        XCTAssertFalse(controller.isActive)
        XCTAssertNil(controller.remainingSeconds)
        XCTAssertEqual(launcher.handles[1].terminateCount, 1)
    }

    @MainActor
    func testControllerHandlesLaunchErrorAndUnexpectedExit() async {
        let suiteName = "CaffeinateBarCoreTests.\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suiteName)!
        defer { defaults.removePersistentDomain(forName: suiteName) }

        let prefs = CaffeinatePreferences(defaults: defaults)
        let launcher = MockLauncher()
        launcher.shouldThrow = true

        let controller = CaffeinateController(launcher: launcher, preferences: prefs, watchPID: 888)
        controller.activate()
        XCTAssertFalse(controller.isActive)
        XCTAssertNotNil(controller.lastError)

        launcher.shouldThrow = false
        controller.activate(preset: .indefinite)
        XCTAssertTrue(controller.isActive)
        XCTAssertNil(controller.lastError)

        launcher.handles[0].simulateUnexpectedExit()
        await Task.yield()
        XCTAssertFalse(controller.isActive)
    }
}
