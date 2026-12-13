import { Capacitor, registerPlugin } from '@capacitor/core'

const nativeNFC = registerPlugin<{
  read(): Promise<{ texts: string[]; serial: string }>
  write(options: { text: string }): Promise<void>
  cancel(): Promise<void>
}>('SentraNFC')
const nativeIOS = () => Capacitor.getPlatform() === 'ios'

// Wristband token on the tag: one NDEF text record "sentra:wb:<32 base64url chars>" (192 random bits, issued by the server).
const PREFIX = 'sentra:wb:'
const TOKEN = /^[A-Za-z0-9_-]{32}$/

/** Token from what a tag or a keyboard-style reader gave us, or null when it is not a SENTRA wristband. */
export function parseWristband(text: string): string | null {
  const t = text.trim()
  const token = t.startsWith(PREFIX) ? t.slice(PREFIX.length) : t
  return TOKEN.test(token) ? token : null
}
export const encodeWristband = (token: string) => PREFIX + token

// Web NFC: Chrome on Android, secure context (https or localhost) only.
interface NdefRecord { recordType: string; encoding?: string; data?: DataView }
interface NdefReader extends EventTarget {
  scan(o?: { signal?: AbortSignal }): Promise<void>
  write(m: { records: { recordType: string; data: string }[] }, o?: { signal?: AbortSignal; overwrite?: boolean }): Promise<void>
}
type NdefCtor = new () => NdefReader
const Reader = (globalThis as unknown as { NDEFReader?: NdefCtor }).NDEFReader

export const nfcSupported = () => nativeIOS() ? Capacitor.isPluginAvailable('SentraNFC') : (!!Reader && window.isSecureContext)

async function nativeOperation<T>(signal: AbortSignal, operation: () => Promise<T>): Promise<T> {
  signal.throwIfAborted()
  const cancel = () => { void nativeNFC.cancel() }
  signal.addEventListener('abort', cancel, { once: true })
  try { return await operation() }
  finally { signal.removeEventListener('abort', cancel) }
}

/** Waits for one tag and returns its text records. Abort the signal to stop listening. */
export function readTag(signal: AbortSignal): Promise<{ texts: string[]; serial: string }> {
  if (nativeIOS()) return nativeOperation(signal, () => nativeNFC.read())
  return new Promise((resolve, reject) => {
    if (!Reader) return reject(new Error('NFC is not available in this browser.'))
    const r = new Reader()
    r.addEventListener('reading', (e) => {
      const { message, serialNumber } = e as Event & { message: { records: NdefRecord[] }; serialNumber: string }
      const texts = message.records.filter((x) => x.recordType === 'text' && x.data)
        .map((x) => new TextDecoder(x.encoding ?? 'utf-8').decode(x.data))
      resolve({ texts, serial: serialNumber })
    }, { once: true })
    r.addEventListener('readingerror', () => reject(new Error('Could not read the tag. Hold it still against the back of the phone.')), { once: true })
    r.scan({ signal }).catch(reject)
  })
}

export async function writeTag(token: string, signal: AbortSignal) {
  if (nativeIOS()) return nativeOperation(signal, () => nativeNFC.write({ text: encodeWristband(token) }))
  if (!Reader) throw new Error('NFC is not available in this browser.')
  await new Reader().write({ records: [{ recordType: 'text', data: encodeWristband(token) }] }, { signal, overwrite: true })
}
