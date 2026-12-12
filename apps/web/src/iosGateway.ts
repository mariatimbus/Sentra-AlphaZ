import { Capacitor, registerPlugin } from '@capacitor/core'
import type { Transmission } from './delivery'

interface GatewayPlugin {
  configure(options: { keyId: string; keyBase64: string }): Promise<{ configured: boolean; keyId: string }>
  status(): Promise<{ configured: boolean; keyId: string }>
  send(options: { envelope: Record<string, unknown> }): Promise<{ result: string; messageId: string; reason?: string }>
}

export const isIosApp = () => Capacitor.isNativePlatform() && Capacitor.getPlatform() === 'ios'
export const bluetoothGateway = registerPlugin<GatewayPlugin>('SentraBluetoothGateway')

/** Prepare a protocol v1 envelope; native iOS signs it with the key held in Keychain and sends it over BLE. */
export async function sendByBluetooth(item: Transmission, staffId: string) {
  const b = item.body
  const message = item.kind === 'message'
  const payload = message
    ? { body: String(b.body ?? '') }
    : {
        incident_id: item.id,
        category: String(b.category ?? 'other'),
        description: String(b.description ?? ''),
        ...(b.location ? { location: b.location } : {}),
      }
  const envelope: Record<string, unknown> = {
    protocol_version: 1,
    message_id: item.id,
    event_id: String(b.event_id ?? ''),
    sender_id: String(b.sender_id ?? staffId),
    recipient_id: message && b.recipient_id ? String(b.recipient_id) : null,
    channel_id: message && b.channel_id ? String(b.channel_id) : null,
    type: message ? 'message' : 'incident_report',
    priority: item.priority,
    created_at: item.createdAt,
    expires_at: item.expiresAt,
    hop_limit: 4,
    payload: JSON.stringify(payload),
  }
  const result = await bluetoothGateway.send({ envelope })
  if (!['accepted', 'duplicate', 'queued'].includes(result.result)) throw Error(result.reason || 'The gateway refused this transmission.')
}
