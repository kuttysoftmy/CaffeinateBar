import AppKit
import CaffeinateBarCore
import ServiceManagement

@MainActor
final class AppDelegate: NSObject, NSApplicationDelegate {
    private let preferences = CaffeinatePreferences()
    private lazy var controller = CaffeinateController(preferences: preferences)

    private var statusItem: NSStatusItem!
    private let menu = NSMenu()

    private let statusHeaderItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    private let toggleItem = NSMenuItem(title: "", action: #selector(toggleCaffeinate), keyEquivalent: "t")
    private let errorItem = NSMenuItem(title: "", action: nil, keyEquivalent: "")
    private let activateOnLaunchItem = NSMenuItem(
        title: "Activate on App Launch",
        action: #selector(toggleActivateOnLaunch),
        keyEquivalent: ""
    )
    private let launchAtLoginItem = NSMenuItem(
        title: "Launch at Login",
        action: #selector(toggleLaunchAtLogin),
        keyEquivalent: ""
    )

    private var presetItems: [(preset: TimerPreset, item: NSMenuItem)] = []
    private var displayFlagItem: NSMenuItem!
    private var idleFlagItem: NSMenuItem!
    private var diskFlagItem: NSMenuItem!
    private var acSystemFlagItem: NSMenuItem!

    func applicationDidFinishLaunching(_ notification: Notification) {
        NSApp.setActivationPolicy(.accessory)

        setupStatusItem()
        buildMenu()

        controller.onStateChanged = { [weak self] in
            self?.refreshUI()
        }

        if preferences.activateOnLaunch {
            controller.activate()
        } else {
            refreshUI()
        }
    }

    func applicationWillTerminate(_ notification: Notification) {
        controller.deactivate()
    }

    private func setupStatusItem() {
        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        guard let button = statusItem.button else { return }
        button.target = self
        button.action = #selector(handleStatusBarClick(_:))
        button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        button.imagePosition = .imageLeading
    }

    private func buildMenu() {
        menu.autoenablesItems = false

        statusHeaderItem.isEnabled = false
        menu.addItem(statusHeaderItem)

        errorItem.isEnabled = false
        errorItem.isHidden = true
        menu.addItem(errorItem)

        toggleItem.target = self
        toggleItem.keyEquivalentModifierMask = [.command]
        menu.addItem(toggleItem)

        menu.addItem(.separator())

        let durationRoot = NSMenuItem(title: "Duration", action: nil, keyEquivalent: "")
        let durationSubmenu = NSMenu()
        presetItems = TimerPreset.allCases.map { preset in
            let item = NSMenuItem(title: preset.title, action: #selector(selectPreset(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = preset.storageKey
            durationSubmenu.addItem(item)
            return (preset, item)
        }
        durationRoot.submenu = durationSubmenu
        menu.addItem(durationRoot)

        let flagsRoot = NSMenuItem(title: "Caffeinate Flags", action: nil, keyEquivalent: "")
        let flagsSubmenu = NSMenu()
        displayFlagItem = makeFlagItem(title: "Prevent Display Sleep (-d)", action: #selector(toggleDisplayFlag))
        idleFlagItem = makeFlagItem(title: "Prevent Idle System Sleep (-i)", action: #selector(toggleIdleFlag))
        diskFlagItem = makeFlagItem(title: "Prevent Disk Sleep (-m)", action: #selector(toggleDiskFlag))
        acSystemFlagItem = makeFlagItem(title: "Prevent AC System Sleep (-s)", action: #selector(toggleACSystemFlag))
        flagsSubmenu.addItem(displayFlagItem)
        flagsSubmenu.addItem(idleFlagItem)
        flagsSubmenu.addItem(diskFlagItem)
        flagsSubmenu.addItem(acSystemFlagItem)
        flagsRoot.submenu = flagsSubmenu
        menu.addItem(flagsRoot)

        menu.addItem(.separator())

        activateOnLaunchItem.target = self
        menu.addItem(activateOnLaunchItem)

        launchAtLoginItem.target = self
        menu.addItem(launchAtLoginItem)

        menu.addItem(.separator())

        let copyCommandItem = NSMenuItem(
            title: "Copy Equivalent Command",
            action: #selector(copyCommand),
            keyEquivalent: "c"
        )
        copyCommandItem.target = self
        menu.addItem(copyCommandItem)

        let quitItem = NSMenuItem(
            title: "Quit CaffeinateBar",
            action: #selector(quitApp),
            keyEquivalent: "q"
        )
        quitItem.target = self
        menu.addItem(quitItem)
    }

    private func makeFlagItem(title: String, action: Selector) -> NSMenuItem {
        let item = NSMenuItem(title: title, action: action, keyEquivalent: "")
        item.target = self
        return item
    }

    private func refreshUI() {
        updateStatusButton()
        updateMenuItems()
    }

    private func updateStatusButton() {
        guard let button = statusItem.button else { return }

        let symbolName = controller.isActive ? "cup.and.saucer.fill" : "cup.and.saucer"
        let accessibilityLabel = controller.isActive ? "CaffeinateBar Active" : "CaffeinateBar Inactive"
        if let image = NSImage(systemSymbolName: symbolName, accessibilityDescription: accessibilityLabel) {
            let config = NSImage.SymbolConfiguration(pointSize: 13, weight: controller.isActive ? .semibold : .regular)
            let configured = image.withSymbolConfiguration(config) ?? image
            configured.isTemplate = true
            button.image = configured
        } else {
            button.title = controller.isActive ? "☕ ON" : "☕"
        }

        if controller.isActive, let remaining = controller.remainingSeconds {
            button.title = " " + formatCompactTime(remaining)
        } else {
            button.title = ""
        }

        var tooltip = controller.isActive
            ? "CaffeinateBar: Awake (\(controller.flags.flagArgument))"
            : "CaffeinateBar: Sleeping normally"
        if controller.isActive, let remaining = controller.remainingSeconds {
            tooltip += " — \(formatRemainingTime(remaining)) remaining"
        }
        tooltip += "\nOption+Click to toggle"
        button.toolTip = tooltip
    }

    private func updateMenuItems() {
        if controller.isActive {
            if let remaining = controller.remainingSeconds {
                statusHeaderItem.title = "Awake (\(controller.flags.flagArgument)) — \(formatRemainingTime(remaining))"
            } else {
                statusHeaderItem.title = "Awake Indefinitely (\(controller.flags.flagArgument))"
            }
            toggleItem.title = "Allow Sleep"
        } else {
            statusHeaderItem.title = "Inactive — Mac can sleep"
            toggleItem.title = "Keep Mac Awake (\(controller.flags.flagArgument))"
        }

        if let error = controller.lastError, !error.isEmpty {
            errorItem.title = "Error: \(error)"
            errorItem.isHidden = false
        } else {
            errorItem.isHidden = true
        }

        for entry in presetItems {
            entry.item.state = (entry.preset == controller.selectedPreset) ? .on : .off
        }

        let flags = controller.flags
        let canDisableSingleFlag = flags.enabledCount > 1
        displayFlagItem.state = flags.preventDisplaySleep ? .on : .off
        idleFlagItem.state = flags.preventIdleSystemSleep ? .on : .off
        diskFlagItem.state = flags.preventDiskSleep ? .on : .off
        acSystemFlagItem.state = flags.preventACSystemSleep ? .on : .off

        displayFlagItem.isEnabled = !flags.preventDisplaySleep || canDisableSingleFlag
        idleFlagItem.isEnabled = !flags.preventIdleSystemSleep || canDisableSingleFlag
        diskFlagItem.isEnabled = !flags.preventDiskSleep || canDisableSingleFlag
        acSystemFlagItem.isEnabled = !flags.preventACSystemSleep || canDisableSingleFlag

        activateOnLaunchItem.state = preferences.activateOnLaunch ? .on : .off

        if isRunningFromAppBundle {
            launchAtLoginItem.isEnabled = true
            launchAtLoginItem.state = (SMAppService.mainApp.status == .enabled) ? .on : .off
        } else {
            launchAtLoginItem.isEnabled = false
            launchAtLoginItem.state = .off
        }
    }

    private var isRunningFromAppBundle: Bool {
        Bundle.main.bundleURL.pathExtension == "app"
    }

    @objc private func handleStatusBarClick(_ sender: Any?) {
        if NSApp.currentEvent?.modifierFlags.contains(.option) == true {
            controller.toggle()
            return
        }
        statusItem.menu = menu
        statusItem.button?.performClick(nil)
        statusItem.menu = nil
    }

    @objc private func toggleCaffeinate() {
        controller.toggle()
    }

    @objc private func selectPreset(_ sender: NSMenuItem) {
        let preset = TimerPreset(storageKey: sender.representedObject as? String)
        controller.activate(preset: preset)
    }

    @objc private func toggleDisplayFlag() {
        var flags = controller.flags
        flags.preventDisplaySleep.toggle()
        controller.updateFlags(flags)
    }

    @objc private func toggleIdleFlag() {
        var flags = controller.flags
        flags.preventIdleSystemSleep.toggle()
        controller.updateFlags(flags)
    }

    @objc private func toggleDiskFlag() {
        var flags = controller.flags
        flags.preventDiskSleep.toggle()
        controller.updateFlags(flags)
    }

    @objc private func toggleACSystemFlag() {
        var flags = controller.flags
        flags.preventACSystemSleep.toggle()
        controller.updateFlags(flags)
    }

    @objc private func toggleActivateOnLaunch() {
        preferences.activateOnLaunch.toggle()
        refreshUI()
    }

    @objc private func toggleLaunchAtLogin() {
        guard isRunningFromAppBundle else { return }
        do {
            if SMAppService.mainApp.status == .enabled {
                try SMAppService.mainApp.unregister()
            } else {
                try SMAppService.mainApp.register()
            }
        } catch {
            NSLog("CaffeinateBar: Launch at Login update failed: %@", error.localizedDescription)
        }
        refreshUI()
    }

    @objc private func copyCommand() {
        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(controller.activeCommandDescription, forType: .string)
    }

    @objc private func quitApp() {
        controller.deactivate()
        NSApp.terminate(nil)
    }
}
