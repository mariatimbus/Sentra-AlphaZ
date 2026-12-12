import Capacitor
import CoreBluetooth
import CryptoKit
import Foundation
import Security

/** iOS central for the SENTRA phone -> BLE gateway contract. The HMAC key stays in Keychain. */
@objc(SentraBluetoothGatewayPlugin)
public final class SentraBluetoothGatewayPlugin: CAPPlugin, CAPBridgedPlugin, CBCentralManagerDelegate, CBPeripheralDelegate {
    public let identifier = "SentraBluetoothGatewayPlugin"
    public let jsName = "SentraBluetoothGateway"
    public let pluginMethods: [CAPPluginMethod] = [
        CAPPluginMethod(name: "configure", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "status", returnType: CAPPluginReturnPromise),
        CAPPluginMethod(name: "send", returnType: CAPPluginReturnPromise)
    ]

    private let serviceId = CBUUID(string: "39530001-996d-4089-838b-bbf647d690c1")
    private let inboxId = CBUUID(string: "39530002-996d-4089-838b-bbf647d690c1")
    private let resultId = CBUUID(string: "39530003-996d-4089-838b-bbf647d690c1")
    private let keyAccount = "sentra.gateway.hmac.v1"
    private var central: CBCentralManager?
    private var call: CAPPluginCall?
    private var envelope: [String: Any]?
    private var peripheral: CBPeripheral?
    private var inbox: CBCharacteristic?
    private var frames: [Data] = []
    private var frameIndex = 0
    private var transferId = UInt16.random(in: 0...UInt16.max)
    private var deadline: DispatchWorkItem?

    @objc func configure(_ call: CAPPluginCall) {
        guard let keyId = call.getString("keyId")?.trimmingCharacters(in: .whitespacesAndNewlines),
              !keyId.isEmpty,
              let encoded = call.getString("keyBase64")?.trimmingCharacters(in: .whitespacesAndNewlines),
              let key = Data(base64Encoded: encoded), key.count >= 32 else {
            call.reject("Enter a key ID and a valid base64 key of at least 32 bytes.")
            return
        }
        let updated = SecItemUpdate(keychainQuery as CFDictionary, [kSecValueData as String: key] as CFDictionary)
        let status: OSStatus
        if updated == errSecItemNotFound {
            var query = keychainQuery
            query[kSecValueData as String] = key
            query[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
            status = SecItemAdd(query as CFDictionary, nil)
        } else { status = updated }
        guard status == errSecSuccess else { call.reject("iOS could not save the gateway key in Keychain."); return }
        UserDefaults.standard.set(keyId, forKey: "sentra.gateway.keyId")
        call.resolve(["configured": true, "keyId": keyId])
    }

    @objc func status(_ call: CAPPluginCall) {
        let configured = loadKey() != nil
        let keyId = UserDefaults.standard.string(forKey: "sentra.gateway.keyId")
            ?? Bundle.main.object(forInfoDictionaryKey: "SentraGatewayKeyId") as? String ?? "pi1"
        call.resolve(["configured": configured, "keyId": keyId])
    }

    @objc func send(_ call: CAPPluginCall) {
        guard self.call == nil else { call.reject("A Bluetooth transmission is already in progress."); return }
        guard let key = loadKey() else { call.reject("Configure the gateway key in Transmission first."); return }
        guard let input = call.getObject("envelope") else { call.reject("Transmission envelope is missing."); return }
        do {
            var signed = input
            let keyId = UserDefaults.standard.string(forKey: "sentra.gateway.keyId") ?? "pi1"
            signed["key_id"] = keyId
            signed["authentication_tag"] = try sign(signed, key: key)
            envelope = signed
            self.call = call
            central = CBCentralManager(delegate: self, queue: .main)
            deadline = DispatchWorkItem { [weak self] in self?.finish(error: "No SENTRA BLE gateway answered. Keep the gateway powered on and nearby.") }
            DispatchQueue.main.asyncAfter(deadline: .now() + 35, execute: deadline!)
        } catch { call.reject(error.localizedDescription) }
    }

    public func centralManagerDidUpdateState(_ central: CBCentralManager) {
        guard call != nil else { return }
        guard central.state == .poweredOn else {
            if central.state == .poweredOff || central.state == .unauthorized || central.state == .unsupported {
                finish(error: "Turn on Bluetooth and allow SENTRA to use it.")
            }
            return
        }
        central.scanForPeripherals(withServices: [serviceId], options: [CBCentralManagerScanOptionAllowDuplicatesKey: false])
    }

    public func centralManager(_ central: CBCentralManager, didDiscover peripheral: CBPeripheral, advertisementData: [String: Any], rssi RSSI: NSNumber) {
        central.stopScan()
        self.peripheral = peripheral
        peripheral.delegate = self
        central.connect(peripheral, options: nil)
    }

    public func centralManager(_ central: CBCentralManager, didFailToConnect peripheral: CBPeripheral, error: Error?) {
        finish(error: error?.localizedDescription ?? "Could not connect to the SENTRA gateway.")
    }

    public func centralManager(_ central: CBCentralManager, didDisconnectPeripheral peripheral: CBPeripheral, error: Error?) {
        if call != nil { finish(error: error?.localizedDescription ?? "Bluetooth connection closed before the gateway replied.") }
    }

    public func centralManager(_ central: CBCentralManager, didConnect peripheral: CBPeripheral) {
        peripheral.discoverServices([serviceId])
    }

    public func peripheral(_ peripheral: CBPeripheral, didDiscoverServices error: Error?) {
        guard error == nil, let service = peripheral.services?.first(where: { $0.uuid == serviceId }) else {
            finish(error: error?.localizedDescription ?? "The connected device is not a SENTRA gateway."); return
        }
        peripheral.discoverCharacteristics([inboxId, resultId], for: service)
    }

    public func peripheral(_ peripheral: CBPeripheral, didDiscoverCharacteristicsFor service: CBService, error: Error?) {
        guard error == nil,
              let inbox = service.characteristics?.first(where: { $0.uuid == inboxId }),
              let result = service.characteristics?.first(where: { $0.uuid == resultId }) else {
            finish(error: error?.localizedDescription ?? "The gateway inbox/result characteristics are missing."); return
        }
        self.inbox = inbox
        peripheral.setNotifyValue(true, for: result)
    }

    public func peripheral(_ peripheral: CBPeripheral, didUpdateNotificationStateFor characteristic: CBCharacteristic, error: Error?) {
        guard characteristic.uuid == resultId else { return }
        guard error == nil, characteristic.isNotifying else { finish(error: "Could not subscribe to gateway acknowledgements."); return }
        do {
            guard let envelope, let inbox else { throw GatewayError.invalidEnvelope }
            let json = try JSONSerialization.data(withJSONObject: envelope, options: [.sortedKeys, .withoutEscapingSlashes])
            let limit = max(20, peripheral.maximumWriteValueLength(for: .withResponse) - 4)
            let count = (json.count + limit - 1) / limit
            guard count > 0, count <= 255 else { throw GatewayError.messageTooLarge }
            transferId = UInt16.random(in: 0...UInt16.max)
            frames = (0..<count).map { index in
                var frame = Data([UInt8(transferId >> 8), UInt8(transferId & 0xff), UInt8(index), UInt8(count)])
                frame.append(json.subdata(in: (index * limit)..<min(json.count, (index + 1) * limit)))
                return frame
            }
            frameIndex = 0
            peripheral.writeValue(frames[0], for: inbox, type: .withResponse)
        } catch { finish(error: error.localizedDescription) }
    }

    public func peripheral(_ peripheral: CBPeripheral, didWriteValueFor characteristic: CBCharacteristic, error: Error?) {
        guard characteristic.uuid == inboxId else { return }
        guard error == nil else { finish(error: error?.localizedDescription ?? "Gateway rejected a BLE frame."); return }
        frameIndex += 1
        if frameIndex < frames.count, let inbox { peripheral.writeValue(frames[frameIndex], for: inbox, type: .withResponse) }
    }

    public func peripheral(_ peripheral: CBPeripheral, didUpdateValueFor characteristic: CBCharacteristic, error: Error?) {
        guard characteristic.uuid == resultId, let value = characteristic.value else { return }
        guard error == nil,
              let result = try? JSONSerialization.jsonObject(with: value) as? [String: Any],
              let messageId = result["message_id"] as? String,
              let expectedId = envelope?["message_id"] as? String,
              messageId.caseInsensitiveCompare(expectedId) == .orderedSame,
              let outcome = result["result"] as? String else { return }
        if ["accepted", "duplicate", "queued"].contains(outcome) {
            finish(value: ["result": outcome, "messageId": messageId, "reason": result["reason"] as? String ?? NSNull()])
        } else {
            finish(error: "The gateway rejected the message: \(result["reason"] as? String ?? outcome)")
        }
    }

    private func sign(_ value: [String: Any], key: Data) throws -> String {
        let required = ["protocol_version", "message_id", "event_id", "sender_id", "type", "priority", "created_at", "expires_at", "payload"]
        guard required.allSatisfy({ value[$0] != nil }),
              let payload = value["payload"] as? String else { throw GatewayError.invalidEnvelope }
        // The protocol orders payload last; keep optional ids empty and the remaining strings byte-for-byte.
        let ordered = [String(describing: value["protocol_version"]!),
                       (value["message_id"] as! String).lowercased(), (value["event_id"] as! String).lowercased(),
                       (value["sender_id"] as! String).lowercased(), (value["recipient_id"] as? String ?? "").lowercased(),
                       (value["channel_id"] as? String ?? "").lowercased(), value["type"] as! String,
                       value["priority"] as! String, value["created_at"] as! String, value["expires_at"] as! String, payload]
        let mac = HMAC<SHA256>.authenticationCode(for: Data(ordered.joined(separator: "\n").utf8), using: SymmetricKey(data: key))
        return Data(mac).base64URLEncodedString()
    }

    private func loadKey() -> Data? {
        let bundledId = Bundle.main.object(forInfoDictionaryKey: "SentraGatewayKeyId") as? String ?? "pi1"
        let bundledKey = (Bundle.main.object(forInfoDictionaryKey: "SentraGatewayKeyBase64") as? String)
            .flatMap { Data(base64Encoded: $0) }.flatMap { $0.count >= 32 ? $0 : nil }
        if let bundledKey {
            let fingerprint = SHA256.hash(data: bundledKey).map { String(format: "%02x", $0) }.joined()
            let marker = "sentra.gateway.preloadedKeyFingerprint"
            if UserDefaults.standard.string(forKey: marker) != fingerprint {
                // Refresh a previous manually entered/stale key once when this preview provisions a new default.
                let update = SecItemUpdate(keychainQuery as CFDictionary, [kSecValueData as String: bundledKey] as CFDictionary)
                var saved = update
                if update == errSecItemNotFound {
                    var add = keychainQuery
                    add[kSecValueData as String] = bundledKey
                    add[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
                    saved = SecItemAdd(add as CFDictionary, nil)
                }
                if saved == errSecSuccess {
                    UserDefaults.standard.set(fingerprint, forKey: marker)
                    UserDefaults.standard.set(bundledId, forKey: "sentra.gateway.keyId")
                    return bundledKey
                }
            }
        }
        var query = keychainQuery
        query[kSecReturnData as String] = true
        query[kSecMatchLimit as String] = kSecMatchLimitOne
        var result: CFTypeRef?
        if SecItemCopyMatching(query as CFDictionary, &result) == errSecSuccess { return result as? Data }

        // Local preview builds can preload the gateway key. Import it into the device-only Keychain.
        guard let key = bundledKey else { return nil }
        var add = keychainQuery
        add[kSecValueData as String] = key
        add[kSecAttrAccessible as String] = kSecAttrAccessibleWhenUnlockedThisDeviceOnly
        guard SecItemAdd(add as CFDictionary, nil) == errSecSuccess else { return nil }
        let fingerprint = SHA256.hash(data: key).map { String(format: "%02x", $0) }.joined()
        UserDefaults.standard.set(fingerprint, forKey: "sentra.gateway.preloadedKeyFingerprint")
        UserDefaults.standard.set(bundledId, forKey: "sentra.gateway.keyId")
        return key
    }

    private var keychainQuery: [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: "app.sentra.ios.gateway", kSecAttrAccount as String: keyAccount]
    }

    private func finish(value: [String: Any]? = nil, error: String? = nil) {
        deadline?.cancel(); deadline = nil
        central?.stopScan()
        if let peripheral { central?.cancelPeripheralConnection(peripheral) }
        if let error { call?.reject(error) } else { call?.resolve(value ?? [:]) }
        call = nil; envelope = nil; peripheral = nil; inbox = nil; frames = []; frameIndex = 0; central = nil
    }

    private enum GatewayError: LocalizedError {
        case invalidEnvelope, messageTooLarge
        var errorDescription: String? {
            switch self {
            case .invalidEnvelope: return "Invalid message envelope."
            case .messageTooLarge: return "Message is too large for BLE."
            }
        }
    }
}

private extension Data {
    func base64URLEncodedString() -> String {
        base64EncodedString().replacingOccurrences(of: "+", with: "-").replacingOccurrences(of: "/", with: "_").replacingOccurrences(of: "=", with: "")
    }
}
