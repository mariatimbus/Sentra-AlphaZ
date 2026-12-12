import UIKit
import Capacitor
import Network

@UIApplicationMain
class AppDelegate: UIResponder, UIApplicationDelegate {

    var window: UIWindow?

    func application(_ application: UIApplication, didFinishLaunchingWithOptions launchOptions: [UIApplication.LaunchOptionsKey: Any]?) -> Bool {
        // Override point for customization after application launch.
        return true
    }

    func applicationWillResignActive(_ application: UIApplication) {
        // Sent when the application is about to move from active to inactive state. This can occur for certain types of temporary interruptions (such as an incoming phone call or SMS message) or when the user quits the application and it begins the transition to the background state.
        // Use this method to pause ongoing tasks, disable timers, and invalidate graphics rendering callbacks. Games should use this method to pause the game.
    }

    func applicationDidEnterBackground(_ application: UIApplication) {
        // Use this method to release shared resources, save user data, invalidate timers, and store enough application state information to restore your application to its current state in case it is terminated later.
        // If your application supports background execution, this method is called instead of applicationWillTerminate: when the user quits.
    }

    func applicationWillEnterForeground(_ application: UIApplication) {
        // Called as part of the transition from the background to the active state; here you can undo many of the changes made on entering the background.
    }

    func applicationDidBecomeActive(_ application: UIApplication) {
        // Restart any tasks that were paused (or not yet started) while the application was inactive. If the application was previously in the background, optionally refresh the user interface.
    }

    func applicationWillTerminate(_ application: UIApplication) {
        // Called when the application is about to terminate. Save data if appropriate. See also applicationDidEnterBackground:.
    }

    func application(_ application: UIApplication,
                     configurationForConnecting connectingSceneSession: UISceneSession,
                     options: UIScene.ConnectionOptions) -> UISceneConfiguration {
        let config = UISceneConfiguration(name: "Default Configuration",
                                          sessionRole: connectingSceneSession.role)
        config.delegateClass = SceneDelegate.self
        return config
    }
}

// Register the local Core NFC bridge; web builds continue using Web NFC.
import CoreNFC

@objc(SentraBridgeViewController)
class SentraBridgeViewController: CAPBridgeViewController {
    private var localHubProbe: NWConnection?
    private var localHubPathMonitor: NWPathMonitor?

    override func capacitorDidLoad() {
        webView?.scrollView.keyboardDismissMode = .interactive
        webView?.allowsBackForwardNavigationGestures = true
        bridge?.registerPluginInstance(SentraBluetoothGatewayPlugin())
        requestLocalHubAccess()
        // Personal-team previews omit NFC entitlements and must not advertise scanning.
        let nfcEnabled = Bundle.main.object(forInfoDictionaryKey: "SentraNFCEnabled") as? Bool ?? true
        if nfcEnabled { bridge?.registerPluginInstance(SentraNFCPlugin()) }
    }

    /** A native TCP attempt triggers iOS's Local Network permission prompt before WebKit fetches the hub. */
    private func requestLocalHubAccess() {
        guard let raw = Bundle.main.object(forInfoDictionaryKey: "SentraHubURL") as? String,
              let components = URLComponents(string: raw),
              let host = components.host,
              let portNumber = components.port,
              let port = NWEndpoint.Port(rawValue: UInt16(portNumber)) else { return }
        let debugPreview = Bundle.main.bundleIdentifier == "app.sentra.preview"
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { path in
            if debugPreview {
                print("SENTRA_NETWORK_PATH satisfied=\(path.status == .satisfied) wifi=\(path.usesInterfaceType(.wifi)) cellular=\(path.usesInterfaceType(.cellular))")
            }
        }
        localHubPathMonitor = monitor
        monitor.start(queue: .main)

        if debugPreview { print("SENTRA_LOCAL_NETWORK_PROBE start \(host):\(portNumber)") }
        let parameters = NWParameters.tcp
        parameters.requiredInterfaceType = .wifi
        let connection = NWConnection(host: NWEndpoint.Host(host), port: port, using: parameters)
        localHubProbe = connection
        connection.stateUpdateHandler = { [weak self, weak connection] state in
            switch state {
            case .waiting(let error): if debugPreview { print("SENTRA_LOCAL_NETWORK_PROBE waiting \(error)") }
            case .ready: if debugPreview { print("SENTRA_LOCAL_NETWORK_PROBE ready") }
                connection?.cancel()
                self?.localHubProbe = nil
            case .failed(let error): if debugPreview { print("SENTRA_LOCAL_NETWORK_PROBE failed \(error)") }
                connection?.cancel()
                self?.localHubProbe = nil
            case .cancelled: if debugPreview { print("SENTRA_LOCAL_NETWORK_PROBE cancelled") }
                connection?.cancel()
                self?.localHubProbe = nil
            default: break
            }
        }
        connection.start(queue: .main)
    }
}

@objc(SentraNFCPlugin)
public class SentraNFCPlugin: CAPPlugin, CAPBridgedPlugin, NFCNDEFReaderSessionDelegate {
    public let identifier = "SentraNFCPlugin"
    public let jsName = "SentraNFC"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "read", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "write", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "cancel", returnType: CAPPluginReturnPromise)
    ]
    private var reader: NFCNDEFReaderSession?
    private var pending: CAPPluginCall?
    private var textToWrite: String?

    @objc func read(_ call: CAPPluginCall) { start(call, text: nil) }
    @objc func write(_ call: CAPPluginCall) {
        guard let text = call.getString("text"), text.hasPrefix("sentra:wb:") else {
            call.reject("Invalid SENTRA wristband text."); return
        }
        start(call, text: text)
    }
    private func start(_ call: CAPPluginCall, text: String?) {
        DispatchQueue.main.async {
            guard NFCNDEFReaderSession.readingAvailable else {
                call.reject("NFC is unavailable. Use a physical iPhone or enter the wristband code."); return
            }
            guard self.pending == nil else { call.reject("An NFC scan is already running."); return }
            self.pending = call
            self.textToWrite = text
            self.reader = NFCNDEFReaderSession(delegate: self, queue: .main, invalidateAfterFirstRead: false)
            self.reader?.alertMessage = text == nil ? "Hold your SENTRA wristband near the top of your iPhone." : "Hold the wristband near the top of your iPhone to write it."
            self.reader?.begin()
        }
    }
    @objc func cancel(_ call: CAPPluginCall) {
        DispatchQueue.main.async {
            self.pending?.reject("NFC scan cancelled.", "AbortError")
            self.pending = nil
            self.reader?.invalidate()
            self.reader = nil
            call.resolve()
        }
    }
    public func readerSession(_ session: NFCNDEFReaderSession, didInvalidateWithError error: Error) {
        pending?.reject(error.localizedDescription)
        pending = nil
        reader = nil
    }
    public func readerSession(_ session: NFCNDEFReaderSession, didDetectNDEFs messages: [NFCNDEFMessage]) {}
    public func readerSession(_ session: NFCNDEFReaderSession, didDetect tags: [NFCNDEFTag]) {
        guard tags.count == 1, let tag = tags.first else {
            session.alertMessage = "Present one wristband at a time."
            session.restartPolling(); return
        }
        session.connect(to: tag) { error in
            if let error { self.finish(session, error: error); return }
            if let text = self.textToWrite {
                tag.queryNDEFStatus { status, capacity, error in
                    if let error { self.finish(session, error: error); return }
                    guard status == .readWrite, let record = NFCNDEFPayload.wellKnownTypeTextPayload(string: text, locale: Locale(identifier: "en")) else {
                        self.finish(session, error: NSError(domain: "SENTRA", code: 1, userInfo: [NSLocalizedDescriptionKey: "This wristband is not writable."])); return
                    }
                    let message = NFCNDEFMessage(records: [record])
                    guard message.length <= capacity else {
                        self.finish(session, error: NSError(domain: "SENTRA", code: 2, userInfo: [NSLocalizedDescriptionKey: "Not enough space on this wristband."])); return
                    }
                    tag.writeNDEF(message) { error in self.finish(session, error: error) }
                }
            } else {
                tag.readNDEF { message, error in
                    if let error { self.finish(session, error: error); return }
                    let texts = message?.records.compactMap { $0.wellKnownTypeTextPayload().0 } ?? []
                    self.finish(session, error: nil, texts: texts)
                }
            }
        }
    }
    private func finish(_ session: NFCNDEFReaderSession, error: Error?, texts: [String] = []) {
        DispatchQueue.main.async {
            if let error {
                self.pending?.reject(error.localizedDescription)
                self.pending = nil
                session.invalidate(errorMessage: error.localizedDescription)
            } else {
                self.pending?.resolve(["texts": texts, "serial": ""])
                self.pending = nil
                session.alertMessage = "Done."
                session.invalidate()
            }
            self.reader = nil
        }
    }
}
