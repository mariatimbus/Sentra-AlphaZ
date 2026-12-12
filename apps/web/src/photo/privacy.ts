import { paddedRegion, type Region } from './policy'

export interface RedactedPhoto { url: string; width: number; height: number; faces: number; fullBlur: boolean }
let detector: Promise<import('@mediapipe/tasks-vision').FaceDetector> | undefined

function canvas(width: number, height: number) {
  const element = document.createElement('canvas')
  element.width = width; element.height = height
  const ctx = element.getContext('2d')
  if (!ctx) throw Error('Image processing is unavailable on this device.')
  return { element, ctx }
}

/** Large padded regions are aggressively pixelated, then blurred; canvas export strips EXIF/GPS. */
function obscure(target: HTMLCanvasElement, regions: Region[]) {
  const ctx = target.getContext('2d')!
  const tiny = canvas(4, 4)
  for (const box of regions) {
    const r = paddedRegion(box, target.width, target.height)
    if (!r.width || !r.height) continue
    tiny.ctx.drawImage(target, r.x, r.y, r.width, r.height, 0, 0, 4, 4)
    ctx.save()
    ctx.beginPath(); ctx.rect(r.x, r.y, r.width, r.height); ctx.clip()
    ctx.imageSmoothingEnabled = true
    // Pixelation is applied even on platforms which do not support canvas filters.
    ctx.filter = 'blur(14px)'
    ctx.drawImage(tiny.element, 0, 0, 4, 4, r.x - 20, r.y - 20, r.width + 40, r.height + 40)
    ctx.restore()
  }
  tiny.element.width = tiny.element.height = 0
}

export async function redact(file: File): Promise<RedactedPhoto> {
  if (!/^image\/(jpeg|png|webp|heic|heif)$/.test(file.type) || file.size > 15 * 1024 * 1024) {
    throw Error('Choose a JPEG, PNG, WebP or supported HEIC photo up to 15 MB.')
  }
  const bitmap = await createImageBitmap(file, { imageOrientation: 'from-image' })
  if (bitmap.width * bitmap.height > 64_000_000) { bitmap.close(); throw Error('This photo is too large. Choose a smaller image.') }
  const scale = Math.min(1, 1280 / Math.max(bitmap.width, bitmap.height))
  const { element, ctx } = canvas(Math.max(1, Math.round(bitmap.width * scale)), Math.max(1, Math.round(bitmap.height * scale)))
  ctx.drawImage(bitmap, 0, 0, element.width, element.height)
  bitmap.close()
  const regions: Region[] = []
  let fullBlur = false
  try {
    try {
      detector ??= import('@mediapipe/tasks-vision').then(async ({ FaceDetector, FilesetResolver }) =>
        FaceDetector.createFromOptions(await FilesetResolver.forVisionTasks('/vision/face/'), {
          baseOptions: { modelAssetPath: '/vision/blaze-face.tflite', delegate: 'CPU' },
          runningMode: 'IMAGE', minDetectionConfidence: 0.35,
        })).catch(error => { detector = undefined; throw error })
      const model = await detector
      const collect = (source: HTMLCanvasElement, x = 0, y = 0) => {
        for (const detection of model.detect(source).detections) {
          const b = detection.boundingBox
          if (b) regions.push({ x: b.originX + x, y: b.originY + y, width: b.width, height: b.height })
        }
      }
      collect(element)
      // Overlapping tiles improve coverage of smaller faces in a crowd.
      const tile = canvas(512, 512)
      for (let y = 0; y < element.height; y += 384) {
        for (let x = 0; x < element.width; x += 384) {
          tile.ctx.clearRect(0, 0, 512, 512)
          tile.ctx.drawImage(element, x, y, Math.min(512, element.width - x), Math.min(512, element.height - y), 0, 0, Math.min(512, element.width - x), Math.min(512, element.height - y))
          collect(tile.element, x, y)
        }
      }
      tile.element.width = tile.element.height = 0
    } catch {
      // Fail closed: never show or offer an unprocessed original when face detection fails.
      fullBlur = true
      regions.push({ x: 0, y: 0, width: element.width, height: element.height })
    }
    obscure(element, regions)
    return { url: element.toDataURL('image/jpeg', 0.82), width: element.width, height: element.height, faces: regions.length, fullBlur }
  } finally { element.width = element.height = 0 }
}

export async function maskMore(photo: RedactedPhoto, region?: Region): Promise<RedactedPhoto> {
  const bitmap = await createImageBitmap(await (await fetch(photo.url)).blob())
  const { element, ctx } = canvas(photo.width, photo.height)
  ctx.drawImage(bitmap, 0, 0); bitmap.close()
  obscure(element, [region ?? { x: 0, y: 0, width: photo.width, height: photo.height }])
  const url = element.toDataURL('image/jpeg', 0.82)
  element.width = element.height = 0
  return { ...photo, url, fullBlur: photo.fullBlur || !region }
}
