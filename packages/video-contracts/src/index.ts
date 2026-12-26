import Ajv from 'ajv'
import schema from '../video-spec.schema.json'
import type { VideoSpecV1 } from './video-spec.generated'

export type VideoSpec = VideoSpecV1
export type VideoScene = VideoSpec['scenes'][number]
export type Layout = VideoScene['layout']
export type SceneKind = NonNullable<VideoScene['kind']>
export type Motion = NonNullable<VideoScene['animation']>

const validateSchema = new Ajv({ allErrors: true }).compile<VideoSpec>(schema)

export function validateVideoSpec(value: unknown): VideoSpec {
  if (!validateSchema(value)) {
    throw new Error(`Invalid VideoSpec: ${new Ajv().errorsText(validateSchema.errors)}`)
  }
  const spec = value
  let end = 0
  const ids = new Set<string>()
  const asset = (ref: string, kind: 'audio' | 'image') => {
    if (!Object.hasOwn(spec.assets, ref) || spec.assets[ref].kind !== kind) {
      throw new Error(`Invalid ${kind} asset reference: ${ref}`)
    }
  }
  for (const [index, scene] of spec.scenes.entries()) {
    if (scene.order !== index + 1 || scene.startMs !== end || ids.has(scene.id)) {
      throw new Error('Scenes must have unique IDs, consecutive order and contiguous timing')
    }
    ids.add(scene.id)
    end = scene.startMs + scene.durationMs
    if (scene.transition.durationMs > scene.durationMs || Math.round(end * spec.output.fps / 1000) <= Math.round(scene.startMs * spec.output.fps / 1000)) {
      throw new Error('Scene transition or frame duration is invalid')
    }
    if (scene.narration) {
      asset(scene.narration.assetRef, 'audio')
      const duration = spec.assets[scene.narration.assetRef].durationMs
      if (duration !== undefined && duration !== scene.durationMs) {
        throw new Error('Scene duration must match its narration duration')
      }
    }
    for (const visual of scene.visuals) asset(visual.assetRef, 'image')
  }
  if (end !== spec.output.durationMs) throw new Error('Scene durations must match output duration')
  if (spec.audio?.voiceover) {
    asset(spec.audio.voiceover.assetRef, 'audio')
    if (spec.scenes.some((scene) => scene.narration)) throw new Error('Global and scene narration cannot be combined')
  }
  if (spec.audio?.music) asset(spec.audio.music.assetRef, 'audio')
  if (spec.theme.logo) asset(spec.theme.logo.assetRef, 'image')
  let previousEnd = 0
  for (const cue of spec.subtitles?.cues ?? []) {
    if (!cue.text.trim() || cue.startMs < previousEnd || cue.endMs <= cue.startMs || cue.endMs > end) {
      throw new Error('Subtitle cues must be ordered, non-overlapping and within the video')
    }
    previousEnd = cue.endMs
  }
  if (spec.disclaimer && spec.disclaimer.showAtMs + spec.disclaimer.durationMs > end) {
    throw new Error('Disclaimer must fit within the video')
  }
  return spec
}

export const demoVideoSpec: VideoSpec = {
  schemaVersion: 1,
  templateKey: 'infographic-v1',
  meta: { channelId: 'demo', projectId: 'demo', scriptVersionId: 'demo-v1', title: 'A better daily routine' },
  output: { width: 1080, height: 1920, fps: 30, format: 'mp4', durationMs: 63000 },
  theme: {
    colors: { primary: '#315f73', secondary: '#e8a87c', background: '#f5f1e8', text: '#173744' },
    fontFamily: 'Arial, sans-serif',
  },
  audio: { music: { assetRef: 'music', volume: 0.25, ducking: true } },
  scenes: [
    { id: '1', order: 1, startMs: 0, durationMs: 9000, layout: 'title-bullets', kind: 'hook', narrationText: 'Small steps can make a difference.', narration: { assetRef: 'voice1', volume: 1 }, content: { title: 'Small steps, brighter days', bullets: ['A simple routine for everyday life'] }, visuals: [], transition: { type: 'fade', durationMs: 500 }, animation: 'pop' },
    { id: '2', order: 2, startMs: 9000, durationMs: 9000, layout: 'image-focus', kind: 'context', narrationText: 'Start with what matters to you.', narration: { assetRef: 'voice2', volume: 1 }, content: { title: 'Start with what matters', bullets: ['Choose a goal that fits your day'] }, visuals: [{ type: 'image', assetRef: 'art', fit: 'cover', motion: 'kenburns' }], transition: { type: 'slide', durationMs: 500 }, animation: 'slide' },
    { id: '3', order: 3, startMs: 18000, durationMs: 9000, layout: 'stat-highlight', kind: 'information', narrationText: 'Consistency is more useful than perfection.', narration: { assetRef: 'voice3', volume: 1 }, content: { title: 'Make it manageable', highlight: { value: '1 step', label: 'at a time' } }, visuals: [], transition: { type: 'fade', durationMs: 500 }, animation: 'zoom' },
    { id: '4', order: 4, startMs: 27000, durationMs: 9000, layout: 'comparison', kind: 'comparison', narrationText: 'Compare your options.', narration: { assetRef: 'voice4', volume: 1 }, content: { title: 'Compare your options', bullets: ['A plan that is too ambitious', 'A plan you can repeat'] }, visuals: [], transition: { type: 'fade', durationMs: 500 }, animation: 'stagger' },
    { id: '5', order: 5, startMs: 36000, durationMs: 9000, layout: 'steps', kind: 'checklist', narrationText: 'Choose, try, and review.', narration: { assetRef: 'voice5', volume: 1 }, content: { title: 'Your checklist', bullets: ['Choose one action', 'Make time for it', 'Review what worked'] }, visuals: [], transition: { type: 'slide', durationMs: 500 }, animation: 'stagger' },
    { id: '6', order: 6, startMs: 45000, durationMs: 9000, layout: 'title-bullets', kind: 'warning', narrationText: 'Adjust your plan when needed.', narration: { assetRef: 'voice6', volume: 1 }, content: { title: 'Leave room to adjust', bullets: ['A missed day is not a failure'] }, visuals: [], transition: { type: 'fade', durationMs: 500 }, animation: 'text-reveal' },
    { id: '7', order: 7, startMs: 54000, durationMs: 9000, layout: 'outro-disclaimer', kind: 'outro', narrationText: 'Take your next step today.', narration: { assetRef: 'voice7', volume: 1 }, content: { title: 'Your next step starts today', cta: 'Save this idea for later' }, visuals: [], transition: { type: 'fade', durationMs: 500 }, animation: 'fade' },
  ],
  subtitles: { style: 'default', cues: [
    { startMs: 0, endMs: 2799, text: 'Small steps can make a difference.' },
    { startMs: 9000, endMs: 11384, text: 'Start with what matters to you.' },
    { startMs: 18000, endMs: 21254, text: 'Consistency is more useful than perfection.' },
    { startMs: 27000, endMs: 29019, text: 'Compare your options.' },
    { startMs: 36000, endMs: 38519, text: 'Choose, try, and review.' },
    { startMs: 45000, endMs: 47269, text: 'Adjust your plan when needed.' },
    { startMs: 54000, endMs: 56289, text: 'Take your next step today.' },
  ] },
  assets: {
    art: { kind: 'image', path: 'demo/abstract.png' },
    music: { kind: 'audio', path: 'demo/music.wav', durationMs: 9000 },
    voice1: { kind: 'audio', path: 'demo/voice-1.wav', durationMs: 9000 },
    voice2: { kind: 'audio', path: 'demo/voice-2.wav', durationMs: 9000 },
    voice3: { kind: 'audio', path: 'demo/voice-3.wav', durationMs: 9000 },
    voice4: { kind: 'audio', path: 'demo/voice-4.wav', durationMs: 9000 },
    voice5: { kind: 'audio', path: 'demo/voice-5.wav', durationMs: 9000 },
    voice6: { kind: 'audio', path: 'demo/voice-6.wav', durationMs: 9000 },
    voice7: { kind: 'audio', path: 'demo/voice-7.wav', durationMs: 9000 },
  },
}
