import type { Category, Priority } from '../types'

export const MODEL = 'onnx-community/TinyCLIP-ViT-8M-16-Text-3M-YFCC15M-ONNX'
export const REVISION = '9463a9c508a344c837ffefe9d724f3827bf2dc79'
export const SCENES = [
  { label: 'a fire with flames or smoke at a public event', type: 'Fire', category: 'fire_safety', priority: 'critical', description: 'Possible fire or smoke observed in a photograph. Check the area and notify fire/safety.' },
  { label: 'people physically fighting or attacking each other', type: 'Fight', category: 'security', priority: 'urgent', description: 'Possible physical altercation observed in a photograph. Confirm what is happening and request security.' },
  { label: 'a person collapsed or lying unconscious on the ground', type: 'Person down', category: 'medical', priority: 'critical', description: 'Possible person down observed in a photograph. Check responsiveness and breathing; request medical help.' },
  { label: 'a liquid leak or spill spreading across the ground', type: 'Leak or spill', category: 'infrastructure', priority: 'urgent', description: 'Possible liquid leak or spill observed in a photograph. Confirm the substance and keep people away from the affected area.' },
  { label: 'an ordinary scene with no visible emergency', type: 'No clear incident', category: 'other', priority: 'normal', description: '' },
] as const satisfies readonly { label: string; type: string; category: Category; priority: Priority; description: string }[]

export interface Score { label: string; score: number }
export interface Suggestion { type: string; category: Category; priority: Priority; description: string; score: number; reviewOnly: boolean }

/** CLIP's label-relative scores are not calibrated incident probabilities. Abstain on ambiguous scenes. */
export function suggest(scores: Score[]): Suggestion | null {
  const sorted = scores.filter(s => Number.isFinite(s.score) && s.score >= 0 && s.score <= 1).sort((a, b) => b.score - a.score)
  const top = sorted[0]
  const scene = SCENES.find(s => s.label === top?.label)
  if (!scene || !top) return null
  const reviewOnly = scene.category === 'other' || top.score < 0.4 || top.score - (sorted[1]?.score ?? 1) < 0.12
  return {
    type: scene.type, category: scene.category, priority: scene.priority,
    description: scene.description, score: top.score, reviewOnly,
  }
}

export interface Region { x: number; y: number; width: number; height: number }
export function paddedRegion(box: Region, width: number, height: number): Region {
  const left = Math.max(0, Math.floor(box.x - box.width * 0.35))
  const top = Math.max(0, Math.floor(box.y - box.height * 0.5))
  return {
    x: left, y: top,
    width: Math.max(0, Math.min(width, Math.ceil(box.x + box.width * 1.35)) - left),
    height: Math.max(0, Math.min(height, Math.ceil(box.y + box.height * 1.5)) - top),
  }
}
