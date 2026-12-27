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
    func delay(_ route: String) -> Int? {
        struct Result: Decodable { let delay: Int? }
        let name = route.addingPercentEncoding(withAllowedCharacters: .alphanumerics) ?? ""
        let query = "timeout=5000&expected=204&url=https%3A%2F%2Fwww.gstatic.com%2Fgenerate_204"
        guard let data = try? api("/proxies/\(name)/delay?\(query)", timeout: 7) else { return nil }
        return (try? JSONDecoder().decode(Result.self, from: data))?.delay
    }

    func probe() throws {
        do {
            _ = try curl(["--fail", "--noproxy", "", "--proxy", "http://127.0.0.1:17896", "--max-time", "10",
                          "-o", "/dev/null", "https://claude.ai/cdn-cgi/trace"])
        } catch { throw Failure.probe }
    }
}

final class Model: ObservableObject {
    enum Delay: Equatable { case measuring, ms(Int), failed }
    @Published private(set) var now: String?
    @Published private(set) var routes: [String] = []
    @Published private(set) var delays: [String: Delay] = [:]
    @Published private(set) var message = "Reading routes…"
    @Published private(set) var switching = false
    @Published private(set) var probing = false
    let controller: Controller
    var changed: () -> Void = {}
    private var revision = 0
    private let queue = DispatchQueue(label: "local.claude-route.control")

    init(_ controller: Controller) { self.controller = controller }

    var online: Bool { now != nil && now != blocked }
    var title: String { now == nil ? "Offline" : now == blocked ? "Blocked" : now! }
    var icon: String { now == nil ? "exclamationmark.shield" : now == blocked ? "shield.slash.fill" : "shield.lefthalf.filled" }

    func refresh() {
        queue.async {
            let result = Result { try self.controller.state() }
            DispatchQueue.main.async { if !self.switching { self.apply(result) } }
        }
    }

    // Control requests are serialized, so a click is never lost behind a refresh.
    func select(_ route: String) {
        guard !switching else { return }
        revision += 1
        switching = true
        probing = false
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
            if now != state.now || routes != state.routes || message.hasSuffix("…") && !probing {
                message = state.now == blocked ? "Pick a route to reconnect" : "Claude access not tested yet"
            }
            (now, routes) = (state.now, state.routes)
        case .failure(let error):
            now = nil
            message = (error as? Failure ?? .offline).rawValue
        }
        changed()
    }

    func measure() {
        guard online, !delays.values.contains(.measuring) else { return }
        for route in routes {
            delays[route] = .measuring
            DispatchQueue.global(qos: .utility).async {
                let value = self.controller.delay(route)
                DispatchQueue.main.async { self.delays[route] = value.map { .ms($0) } ?? .failed }
            }
        }
    }

    func probe() {
        guard online, !probing else { return }
        let started = revision
        probing = true
        message = "Testing Claude…"
        DispatchQueue.global(qos: .utility).async {
            let failed = (try? self.controller.probe()) == nil
            DispatchQueue.main.async {
                guard self.revision == started else { return }
                self.probing = false
                self.message = failed ? Failure.probe.rawValue : "Claude answered at "
                    + Date().formatted(date: .omitted, time: .shortened)
            }
        }
    }
}

struct Panel: View {
    @ObservedObject var model: Model

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack(spacing: 10) {
                Image(systemName: model.icon).font(.system(size: 20)).accessibilityHidden(true)
                    .foregroundStyle(model.now == nil ? .orange : model.online ? Color.accentColor : .red)
                VStack(alignment: .leading, spacing: 2) {
                    Text(model.title).font(.headline).lineLimit(1)
                    Text(model.message).font(.caption).foregroundStyle(.secondary)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer(minLength: 0)
                Button(action: model.measure) { Image(systemName: "arrow.clockwise") }
                    .buttonStyle(.borderless).disabled(!model.online)
                    .help("Measure every route without switching").accessibilityLabel("Measure routes")
            }
            Divider()
            ForEach(model.routes, id: \.self) { route in
                Button { model.select(route) } label: {
                    HStack {
                        Image(systemName: model.now == route ? "checkmark.circle.fill" : "circle")
                            .foregroundStyle(model.now == route ? Color.accentColor : .secondary)
                        Text(route).lineLimit(1)
                        Spacer()
                        delay(route).font(.caption).monospacedDigit()
                    }.contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityAddTraits(model.now == route ? .isSelected : [])
            }
            .disabled(model.switching || model.now == nil)
            HStack {
                Button("Test Claude", action: model.probe).disabled(!model.online || model.probing)
                Spacer()
                Button("Block", role: .destructive) { model.select(blocked) }
                    .disabled(model.switching || !model.online)
                Button("Quit") { NSApp.terminate(nil) }
            }
            Text("Manual switching only. No fallback to a direct connection.")
                .font(.caption2).foregroundStyle(.secondary)
        }
        .padding(14).frame(width: 320)
    }

    @ViewBuilder private func delay(_ route: String) -> some View {
        switch model.delays[route] {
        case .measuring: ProgressView().controlSize(.mini)
        case .ms(let value): Text("\(value) ms").foregroundStyle(value < 1500 ? .green : .orange)
        case .failed: Text("failed").foregroundStyle(.red)
        case nil: Text("—").foregroundStyle(.secondary)
        }
    }
}

final class App: NSObject, NSApplicationDelegate {
    private let item = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
    private let popover = NSPopover()
    private let model: Model
    private var timer: Timer?

    init(_ controller: Controller) { model = Model(controller) }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let host = NSHostingController(rootView: Panel(model: model))
        host.sizingOptions = .preferredContentSize
        popover.contentViewController = host
        popover.behavior = .transient
        item.button?.imagePosition = .imageLeading
        item.button?.target = self
        item.button?.action = #selector(toggle)
        model.changed = { [weak self] in self?.draw() }
        draw()
        model.refresh()
        timer = Timer.scheduledTimer(withTimeInterval: 30, repeats: true) { [weak self] _ in self?.model.refresh() }
    }

    private func draw() {
        item.button?.image = NSImage(systemSymbolName: model.icon, accessibilityDescription: "Claude route")
        item.button?.title = " " + model.title
    }

    @objc private func toggle() {
        guard let button = item.button, !popover.isShown else { return popover.performClose(nil) }
        NSApp.activate(ignoringOtherApps: true)
        popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
        popover.contentViewController?.view.window?.makeKey()
        model.refresh()
        model.measure()
    }
}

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
