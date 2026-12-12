import { env, pipeline, RawImage } from '@huggingface/transformers'
import { MODEL, REVISION, SCENES, suggest } from './policy'

env.allowLocalModels = false
env.useBrowserCache = true
env.backends.onnx.wasm!.numThreads = 1
env.backends.onnx.wasm!.wasmPaths = `${self.location.origin}/vision/ort/`

let classifier: ReturnType<typeof pipeline<'zero-shot-image-classification'>> | undefined
self.onmessage = async (event: MessageEvent<{ image: string }>) => {
  try {
    // Only public model files are downloaded. The input is a local, already redacted data URL.
    classifier ??= pipeline('zero-shot-image-classification', MODEL, {
      revision: REVISION, device: 'wasm', dtype: 'q8',
      progress_callback: (progress) => {
        const p = progress as { status: string; progress?: number }
        self.postMessage({ type: 'progress', text: p.status === 'progress' ? `Preparing model: ${Math.round(p.progress ?? 0)}%` : 'Preparing on-device model…' })
      },
    }).catch(error => { classifier = undefined; throw error })
    const model = await classifier
    self.postMessage({ type: 'progress', text: 'Recognising the scene on this device…' })
    const image = await RawImage.fromURL(event.data.image)
    const scores = await model(image, SCENES.map(s => s.label), { hypothesis_template: 'This is a photo of {}.' })
    self.postMessage({ type: 'result', suggestion: suggest(scores.flat()) })
  } catch {
    self.postMessage({ type: 'error', text: 'The on-device model could not run. Its first download needs a connection and enough free memory. You can still file a manual report.' })
  }
}
