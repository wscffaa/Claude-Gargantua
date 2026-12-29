import AppKit
import SwiftUI

// Menu bar selector for the dedicated core. It lists whatever the claude-egress
// group contains and never picks a route by itself.
let blocked = "REJECT"

enum Failure: String, Error {
    case offline = "The dedicated core is not responding"
    case mismatch = "The claude-egress group must be a selector starting with REJECT and without DIRECT"
    case unknown = "That route is not in the group"
    case drain = "Route changed, but old connections were not closed"
    case probe = "Claude did not answer on this route"
}

enum Delay: Equatable { case measuring, ms(Int), timeout, failed }

struct Controller {
    let socket: String
    private let group = "/proxies/claude-egress"

    private func curl(_ args: [String]) throws -> Data {
        let process = Process(), output = Pipe()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/curl")
        process.arguments = ["-q", "-sS"] + args
        process.environment = ["PATH": "/usr/bin:/bin"]
        process.standardOutput = output
        process.standardError = FileHandle.nullDevice
        try process.run()
        let data = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0 else { throw Failure.offline }
        return data
    }

    private func api(_ path: String, _ args: [String] = [], timeout: Int = 2) throws -> Data {
        try curl(["--unix-socket", socket, "--noproxy", "*", "--max-time", "\(timeout)"]
                 + args + ["http://localhost" + path])
    }

    func state() throws -> (now: String, routes: [String]) {
        struct Selector: Decodable { let type: String; let now: String; let all: [String] }
        let data = try api(group, ["--fail"])
        guard let s = try? JSONDecoder().decode(Selector.self, from: data), s.type == "Selector",
              s.all.first == blocked, !s.all.contains("DIRECT") else { throw Failure.mismatch }
        return (s.now, s.all.filter { $0 != blocked })
    }

    func select(_ route: String) throws {
        guard try route == blocked || state().routes.contains(route) else { throw Failure.unknown }
        let body = String(decoding: try JSONEncoder().encode(["name": route]), as: UTF8.self)
        _ = try api(group, ["--fail", "-X", "PUT", "-H", "Content-Type: application/json", "-d", body])
        // Existing connections would otherwise keep the previous route.
        do { _ = try api("/connections", ["--fail", "-X", "DELETE"]) } catch { throw Failure.drain }
        guard try state().now == route else { throw Failure.mismatch }
    }

    // Measures one outbound without selecting it and without contacting Claude.
    func delay(_ route: String) -> Delay {
        struct Result: Decodable { let delay: Int?; let message: String? }
        let name = route.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        let query = "timeout=5000&expected=204&url=https%3A%2F%2Fwww.gstatic.com%2Fgenerate_204"
        // No --fail here: the core answers a timeout with HTTP 504 and a message.
        guard let data = try? api("/proxies/\(name)/delay?\(query)", timeout: 7),
              let result = try? JSONDecoder().decode(Result.self, from: data) else { return .failed }
        if let value = result.delay, value > 0 { return .ms(value) }
        return result.message?.lowercased() == "timeout" ? .timeout : .failed
    }

    // Returns the country code that Claude sees and the time the request took.
    func probe() throws -> String {
        let start = Date()
        guard let data = try? curl(["--fail", "--noproxy", "", "--proxy", "http://127.0.0.1:17896", "--max-time", "10",
                                    "https://claude.ai/cdn-cgi/trace"]),
              let place = String(decoding: data, as: UTF8.self).split(separator: "\n")
                .first(where: { $0.hasPrefix("loc=") })?.dropFirst(4),
              place.count == 2, place.allSatisfy({ $0.isASCII && $0.isUppercase }) else { throw Failure.probe }
        return "\(place) · \(Int(-start.timeIntervalSinceNow * 1000)) ms"
    }
}

final class Model: ObservableObject {
    @Published private(set) var now: String?
    @Published private(set) var routes: [String] = []
    @Published private(set) var delays: [String: Delay] = [:]
    @Published private(set) var measuredAt: Date?
    @Published private(set) var reached = false
    @Published private(set) var message = "Reading routes…"
    @Published private(set) var switching = false
    @Published private(set) var probing = false
    let controller: Controller
    var changed: () -> Void = {}
    private var revision = 0
    private let queue = DispatchQueue(label: "local.claude-route.control")

    init(_ controller: Controller) { self.controller = controller }

    var online: Bool { now != nil && now != blocked }
    var measuring: Bool { delays.values.contains(.measuring) }
    var title: String { now == nil ? "Offline" : now == blocked ? "Blocked" : now! }
    var icon: String {
        if now == blocked { return "shield.slash.fill" }
        let delay = now.flatMap { delays[$0] }
        return now == nil || delay == .timeout || delay == .failed ? "exclamationmark.shield" : "shield.lefthalf.filled"
    }
    var tint: Color { now == nil ? .orange : now == blocked ? .red : reached ? .green : .accentColor }

    func refresh() {
        queue.async {
            let result = Result { try self.controller.state() }
            DispatchQueue.main.async {
                if self.switching { self.invalidateProbe() }
                else { self.apply(result) }
            }
        }
    }

    private func invalidateProbe() {
        revision += 1
        probing = false
        reached = false
    }

    // Control requests are serialized, so a click is never lost behind a refresh.
    func select(_ route: String) {
        guard !switching else { return }
        invalidateProbe()
        switching = true
        measuredAt = nil
        message = "Switching…"
        queue.async {
            var failure: Error?
            do { try self.controller.select(route) } catch { failure = error }
            let result = Result { try self.controller.state() }
            DispatchQueue.main.async {
                self.switching = false
                self.apply(result)
                if let failure { self.message = (failure as? Failure ?? .offline).rawValue }
            }
        }
    }

    private func apply(_ result: Result<(now: String, routes: [String]), Error>) {
        switch result {
        case .success(let state):
            let stateChanged = now != state.now || routes != state.routes
            if stateChanged { invalidateProbe() }
            if stateChanged || message.hasSuffix("…") && !probing {
                message = state.now == blocked ? "Pick a route to reconnect" : "Claude access not tested yet"
            }
            (now, routes) = (state.now, state.routes)
        case .failure(let error):
            if now != nil { invalidateProbe() }
            now = nil
            message = (error as? Failure ?? .offline).rawValue
        }
        changed()
    }

    // Opening the panel reuses results for 30 seconds.
    func measureIfStale() {
        if measuredAt.map({ -$0.timeIntervalSinceNow > 30 }) ?? true { measure() }
    }

    func measure() {
        guard online, !measuring else { return }
        measuredAt = Date()
        delays = delays.filter { routes.contains($0.key) }
        for route in routes {
            delays[route] = .measuring
            DispatchQueue.global(qos: .utility).async {
                let value = self.controller.delay(route)
                DispatchQueue.main.async {
                    self.delays[route] = value
                    self.changed()
                }
            }
        }
    }

    func probe() {
        guard let probedRoute = now, online, !switching, !probing else { return }
        let started = revision
        probing = true
        reached = false
        message = "Testing Claude…"
        DispatchQueue.global(qos: .utility).async {
            let result = try? self.controller.probe()
            DispatchQueue.main.async {
                guard self.revision == started, self.now == probedRoute else { return }
                self.probing = false
                self.reached = result != nil
                self.message = result.map { "Claude answered · " + $0 } ?? Failure.probe.rawValue
            }
        }
    }

    #if SNAPSHOT
    func preview(_ route: String, _ values: [String: Delay], _ text: String, reached passed: Bool = false) {
        (now, routes, delays, message, reached) = (route, ["Home A · via relay", "Home A · direct", "Home B"], values, text, passed)
        measuredAt = values.isEmpty ? nil : Date()
    }
    #endif
}

struct Row: View {
    let route: String
    let selected: Bool
    let delay: Delay?
    let action: () -> Void
    @State private var hover = false
    @Environment(\.isEnabled) private var enabled

    var body: some View {
        Button(action: action) {
            HStack(spacing: 10) {
                Image(systemName: selected ? "checkmark.circle.fill" : "circle").font(.system(size: 16))
                    .foregroundStyle(selected ? Color.accentColor : .secondary)
                Text(route).font(.system(size: 13, weight: selected ? .semibold : .regular)).lineLimit(1)
                Spacer(minLength: 8)
                value.font(.system(size: 12)).monospacedDigit()
            }
            .padding(.horizontal, 10).padding(.vertical, 8)
            .background(RoundedRectangle(cornerRadius: 8).fill(
                selected ? Color.accentColor.opacity(0.14) : Color.primary.opacity(hover && enabled ? 0.07 : 0)))
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onHover { hover = $0 }
        .accessibilityAddTraits(selected ? .isSelected : [])
    }

    @ViewBuilder private var value: some View {
        switch delay {
        case .measuring: ProgressView().controlSize(.mini)
        case .ms(let time): Text("\(time) ms").foregroundStyle(time < 1500 ? .green : .orange)
        case .timeout: Text("timeout").foregroundStyle(.red)
        case .failed: Text("failed").foregroundStyle(.red)
        case nil: Text("—").foregroundStyle(.secondary)
        }
    }
}

struct Panel: View {
    @ObservedObject var model: Model

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 11) {
                Image(systemName: model.icon).font(.system(size: 18, weight: .medium)).foregroundStyle(model.tint)
                    .frame(width: 38, height: 38).background(Circle().fill(model.tint.opacity(0.15)))
                    .accessibilityHidden(true)
                VStack(alignment: .leading, spacing: 2) {
                    Text(model.title).font(.system(size: 15, weight: .semibold)).lineLimit(1)
                    Text(model.message).font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
            }
            if let now = model.now { path(now) }
            Divider()
            VStack(spacing: 2) {
                HStack {
                    Text("Routes").fontWeight(.semibold)
                    Spacer()
                    if let time = model.measuredAt, !model.measuring {
                        Text("Measured " + time.formatted(date: .omitted, time: .shortened))
                    }
                    Button(action: model.measure) { Image(systemName: "arrow.clockwise") }
                        .buttonStyle(.borderless).disabled(!model.online || model.measuring)
                        .help("Measure every route without switching").accessibilityLabel("Measure routes")
                }
                .font(.system(size: 11)).foregroundStyle(.secondary).padding(.horizontal, 10)
                ForEach(model.routes, id: \.self) { route in
                    Row(route: route, selected: model.now == route, delay: model.delays[route]) { model.select(route) }
                }
                .disabled(model.switching || model.now == nil)
            }
            HStack {
                Button(action: model.probe) {
                    Label("Test Claude", systemImage: "waveform.path.ecg").frame(maxWidth: .infinity)
                }
                .disabled(!model.online || model.switching || model.probing)
                Button(role: .destructive) { model.select(blocked) } label: {
                    Label("Block", systemImage: "nosign").frame(maxWidth: .infinity)
                }
                .disabled(model.switching || !model.online)
            }
            .controlSize(.large)
            HStack {
                Text("Never falls back to a direct connection.").foregroundStyle(.secondary)
                Spacer()
                Button("Quit") { NSApp.terminate(nil) }.buttonStyle(.borderless)
            }
            .font(.system(size: 11))
        }
        .padding(14).frame(width: 320)
    }

    private func path(_ now: String) -> some View {
        let hops = now == blocked ? ["Mac", "Claude"] : ["Mac", now, "Claude"]
        return HStack(spacing: 5) {
            ForEach(Array(hops.enumerated()), id: \.offset) { index, hop in
                if index > 0 {
                    Image(systemName: now == blocked ? "xmark" : "chevron.right").font(.system(size: 8, weight: .bold))
                        .foregroundStyle(now == blocked ? Color.red : .secondary)
                }
                Text(hop).font(.system(size: 11, weight: .medium)).lineLimit(1)
                    .padding(.horizontal, 6).padding(.vertical, 3)
                    .background(Capsule().fill(hop == now ? Color.accentColor.opacity(0.2) : Color.primary.opacity(0.07)))
            }
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(now == blocked ? "Mac is disconnected from Claude" : hops.joined(separator: " to "))
    }
}

final class App: NSObject, NSApplicationDelegate {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let popover = NSPopover()
    private let model: Model
    private var timer: Timer?
    private var window: NSWindow?

    init(_ controller: Controller) { model = Model(controller) }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let host = NSHostingController(rootView: Panel(model: model))
        host.sizingOptions = .preferredContentSize
        popover.contentViewController = host
        popover.behavior = .transient
        item.button?.imagePosition = .imageOnly
        item.button?.target = self
        item.button?.action = #selector(toggle)
        model.changed = { [weak self] in self?.draw() }
        draw()
        model.refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.model.refresh() }
    }

    private func draw() {
        item.button?.image = NSImage(systemSymbolName: model.icon, accessibilityDescription: "Claude route")
        item.button?.toolTip = "Claude route: " + model.title
    }

    @objc private func toggle() {
        guard let button = item.button, !popover.isShown else { return popover.performClose(nil) }
        NSApp.activate(ignoringOtherApps: true)
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        popover.contentViewController?.view.window?.makeKey()
        model.refresh()
        model.measureIfStale()
    }

    // The menu bar can hide the icon when it is full. Opening the app again shows a window instead.
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        let shown = window ?? NSWindow(contentViewController: NSHostingController(rootView: Panel(model: model)))
        if window == nil {
            shown.title = "Claude Route"
            shown.styleMask = [.titled, .closable]
            shown.isReleasedWhenClosed = false
            shown.center()
            window = shown
        }
        NSApp.activate(ignoringOtherApps: true)
        shown.makeKeyAndOrderFront(nil)
        model.refresh()
        model.measureIfStale()
        return false
    }
}

#if SNAPSHOT
// Renders README images from sample data: swiftc -D SNAPSHOT ClaudeRoute.swift, then run it with a folder.
func snapshot(_ folder: String) {
    let delays: [String: Delay] = ["Home A · via relay": .ms(412), "Home A · direct": .ms(1630), "Home B": .timeout]
    let states: [(String, (Model) -> Void)] = [
        ("route", { $0.preview("Home A · via relay", delays, "Claude answered · US · 874 ms", reached: true) }),
        ("blocked", { $0.preview(blocked, [:], "Pick a route to reconnect") }),
    ]
    for (name, setup) in states {
        for look in [NSAppearance.Name.aqua, .darkAqua] {
            let model = Model(Controller(socket: ""))
            setup(model)
            let view = NSHostingView(rootView: Panel(model: model).background(Color(nsColor: .windowBackgroundColor)))
            let window = NSWindow(contentRect: NSRect(origin: NSPoint(x: -5000, y: -5000), size: view.fittingSize),
                                  styleMask: .borderless, backing: .buffered, defer: false)
            window.appearance = NSAppearance(named: look)
            window.contentView = view
            window.orderBack(nil)
            RunLoop.main.run(until: Date().addingTimeInterval(0.3))
            let image = view.bitmapImageRepForCachingDisplay(in: view.bounds)!
            view.cacheDisplay(in: view.bounds, to: image)
            let file = "\(folder)/claude-route-\(name)-\(look == .aqua ? "light" : "dark").png"
            try! image.representation(using: .png, properties: [:])!.write(to: URL(fileURLWithPath: file))
        }
    }
}
_ = NSApplication.shared
snapshot(CommandLine.arguments[1])
exit(0)
#endif

// Usage: ClaudeRoute [--socket PATH] [--status | --select ROUTE]
var args = Array(CommandLine.arguments.dropFirst())
var socketPath = NSHomeDirectory() + "/.config/claude-egress/control.sock"
if args.count >= 2, args[0] == "--socket" {
    socketPath = args[1]
    args.removeFirst(2)
}
let controller = Controller(socket: socketPath)
if let command = args.first, command == "--status" || command == "--select" {
    do {
        if command == "--select" {
            guard args.count == 2 else { exit(2) }
            try controller.select(args[1])
        }
        print(try controller.state().now)
        exit(0)
    } catch {
        FileHandle.standardError.write(Data(((error as? Failure ?? .offline).rawValue + "\n").utf8))
        exit(1)
    }
}
let app = NSApplication.shared
let delegate = App(controller)
app.delegate = delegate
app.setActivationPolicy(.accessory)
app.run()
