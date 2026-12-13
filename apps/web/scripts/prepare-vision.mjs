import { copyFile, mkdir, readdir, readFile, rm } from 'node:fs/promises'
import { dirname, resolve } from 'node:path'
import { createRequire } from 'node:module'
import { createHash } from 'node:crypto'

const require = createRequire(import.meta.url)
const root = resolve(import.meta.dirname, '..')
const face = dirname(require.resolve('@mediapipe/tasks-vision'))
const ort = dirname(require.resolve('onnxruntime-web'))
for (const [source, destination, accept] of [
  [resolve(face, 'wasm'), resolve(root, 'public/vision/face'), name => /\.(wasm|js)$/.test(name)],
  [ort, resolve(root, 'public/vision/ort'), name => /^ort-wasm.*\.(wasm|mjs)$/.test(name)],
]) {
  const files = (await readdir(source)).filter(accept)
  if (!files.length) throw Error(`Missing vision runtime files in ${source}`)
  await rm(destination, { recursive: true, force: true })
  await mkdir(destination, { recursive: true })
  for (const name of files) await copyFile(resolve(source, name), resolve(destination, name))
  console.log(`Prepared ${files.length} local runtime assets in ${destination.replace(root, '.')}`)
}
const model = await readFile(resolve(root, 'public/vision/blaze-face.tflite'))
const digest = createHash('sha256').update(model).digest('hex')
if (digest !== 'b4578f35940bf5a1a655214a1cce5cab13eba73c1297cd78e1a04c2380b0152f') throw Error('Face detector checksum mismatch')
console.log(`Face detector verified: ${digest}`)
