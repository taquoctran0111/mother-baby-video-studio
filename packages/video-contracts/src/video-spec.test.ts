import { describe, expect, it } from 'vitest'
import fixture from '../fixtures/demo.json'
import invalidFixture from '../fixtures/invalid-layout.json'
import vietnameseFixture from '../fixtures/vietnamese.json'
import { demoVideoSpec, validateVideoSpec } from './index'

describe('VideoSpec validation', () => {
  it('accepts both the smoke fixture and the full demo', () => {
    expect(validateVideoSpec(fixture).output.durationMs).toBe(1000)
    expect(validateVideoSpec(vietnameseFixture).output.width).toBe(1080)
    expect(validateVideoSpec(demoVideoSpec).output.durationMs).toBe(63000)
  })

  it('rejects invalid layout and non-contiguous timing', () => {
    const invalid = structuredClone(demoVideoSpec)
    invalid.scenes[1].startMs++
    expect(() => validateVideoSpec(invalid)).toThrow('contiguous')
    expect(() => validateVideoSpec(invalidFixture)).toThrow('Invalid VideoSpec')
  })

  it('rejects missing or incorrectly typed assets', () => {
    const invalid = structuredClone(demoVideoSpec)
    invalid.scenes[0].visuals = [{ type: 'image', assetRef: 'missing', fit: 'cover' }]
    expect(() => validateVideoSpec(invalid)).toThrow('asset reference')
    invalid.assets.missing = { kind: 'audio', path: 'voice.wav' }
    expect(() => validateVideoSpec(invalid)).toThrow('asset reference')
  })

  it('rejects overlapping subtitles and double narration', () => {
    const invalid = structuredClone(demoVideoSpec)
    invalid.subtitles!.cues[0].text = ' '
    expect(() => validateVideoSpec(invalid)).toThrow('Subtitle cues')
    invalid.subtitles!.cues[0].text = 'Valid'
    invalid.subtitles!.cues[1].startMs = 100
    expect(() => validateVideoSpec(invalid)).toThrow('Subtitle cues')
    invalid.subtitles = undefined
    invalid.assets.voice = { kind: 'audio', path: 'voice.wav' }
    invalid.audio = { voiceover: { assetRef: 'voice', volume: 1 } }
    invalid.scenes[0].narration = { assetRef: 'voice', volume: 1 }
    expect(() => validateVideoSpec(invalid)).toThrow('cannot be combined')
  })

  it('rejects scene narration whose declared duration does not match the scene', () => {
    const invalid = structuredClone(demoVideoSpec)
    invalid.assets.voice1.durationMs = 8000
    expect(() => validateVideoSpec(invalid)).toThrow('narration duration')
  })
})
