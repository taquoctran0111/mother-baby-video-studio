import React from 'react'
import { AbsoluteFill, Audio, Img, Sequence, interpolate, staticFile, useCurrentFrame, useVideoConfig } from 'remotion'
import type { Motion, VideoScene, VideoSpec } from '@mother-baby/video-contracts'

export const msToFrame = (ms: number, fps: number) => Math.round(ms * fps / 1000)

const source = (path: string) => /^(https?:|data:|blob:)/.test(path) ? path : staticFile(path)

const entrance = (frame: number, fps: number, motion: Motion, delay = 0): React.CSSProperties => {
  const progress = interpolate(frame - delay, [0, Math.max(1, fps * 0.6)], [0, 1], { extrapolateLeft: 'clamp', extrapolateRight: 'clamp' })
  return {
    opacity: progress,
    transform: motion === 'slide' ? `translateY(${(1 - progress) * 70}px)` : motion === 'zoom' || motion === 'pop' ? `scale(${0.85 + progress * 0.15})` : undefined,
    clipPath: motion === 'text-reveal' ? `inset(0 ${100 - progress * 100}% 0 0)` : undefined,
  }
}

type SceneProps = { scene: VideoScene; spec: VideoSpec }

const SceneContent: React.FC<SceneProps & { marker?: string; variant?: 'comparison' | 'checklist' | 'center' }> = ({ scene, spec, marker, variant }) => {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  const { colors } = spec.theme
  const motion = scene.animation ?? 'fade'
  return (
    <div style={{ position: 'relative', zIndex: 1, padding: variant === 'center' ? '420px 82px 280px' : '190px 82px 280px', width: '100%', boxSizing: 'border-box', textAlign: variant === 'center' ? 'center' : 'left' }}>
      {marker && <div style={{ color: colors.primary, fontSize: 44, fontWeight: 800, marginBottom: 35 }}>{marker}</div>}
      <div style={{ fontSize: 82, lineHeight: 1.12, fontWeight: 800, ...entrance(frame, fps, motion) }}>{scene.content.title}</div>
      {scene.content.highlight && <div style={{ marginTop: 65, color: colors.primary, ...entrance(frame, fps, 'pop', 6) }}><div style={{ fontSize: 120, fontWeight: 900 }}>{scene.content.highlight.value}</div><div style={{ fontSize: 48 }}>{scene.content.highlight.label}</div></div>}
      <div style={{ display: variant === 'comparison' ? 'flex' : 'block', gap: 24 }}>
        {scene.content.bullets?.map((bullet, index) => (
          <div key={index} style={{ display: 'flex', flex: 1, gap: 24, marginTop: 40, fontSize: 48, lineHeight: 1.3, ...(variant === 'comparison' ? { background: index % 2 ? colors.secondary : colors.primary, color: colors.background, borderRadius: 28, padding: 28 } : {}), ...entrance(frame, fps, motion === 'stagger' ? 'slide' : motion, 8 + index * 6) }}>
            {variant !== 'comparison' && <span style={{ color: colors.secondary }}>{variant === 'checklist' ? `${index + 1}.` : '●'}</span>}<span>{bullet}</span>
          </div>
        ))}
      </div>
      {scene.content.cta && <div style={{ marginTop: 70, background: colors.primary, color: colors.background, borderRadius: 28, padding: 28, fontSize: 46, fontWeight: 700, ...entrance(frame, fps, 'pop', 12) }}>{scene.content.cta}</div>}
    </div>
  )
}

export const HookScene: React.FC<SceneProps> = (props) => <SceneContent {...props} variant="center" />
export const ContextScene: React.FC<SceneProps> = (props) => <SceneContent {...props} />
export const InformationScene: React.FC<SceneProps> = (props) => <SceneContent {...props} />
export const ComparisonScene: React.FC<SceneProps> = (props) => <SceneContent {...props} variant="comparison" />
export const ChecklistScene: React.FC<SceneProps> = (props) => <SceneContent {...props} variant="checklist" />
export const WarningScene: React.FC<SceneProps> = (props) => <SceneContent {...props} marker="!" />
export const OutroScene: React.FC<SceneProps> = (props) => <SceneContent {...props} variant="center" />

const sceneComponents = { hook: HookScene, context: ContextScene, information: InformationScene, comparison: ComparisonScene, checklist: ChecklistScene, warning: WarningScene, outro: OutroScene }
const layoutKind = { 'title-bullets': 'information', 'stat-highlight': 'information', comparison: 'comparison', steps: 'checklist', 'image-focus': 'context', 'outro-disclaimer': 'outro' } as const

const SceneView: React.FC<SceneProps> = ({ scene, spec }) => {
  const frame = useCurrentFrame()
  const { fps } = useVideoConfig()
  const transitionFrames = msToFrame(scene.transition.durationMs, fps)
  const progress = transitionFrames > 0 ? Math.min(1, frame / transitionFrames) : 1
  const visual = scene.visuals[0]
  const asset = visual && spec.assets[visual.assetRef]
  const Component = sceneComponents[scene.kind ?? layoutKind[scene.layout]]
  return (
    <AbsoluteFill style={{ backgroundColor: spec.theme.colors.background, opacity: scene.transition.type === 'fade' ? progress : 1, transform: scene.transition.type === 'slide' ? `translateX(${(1 - progress) * 100}%)` : undefined }}>
      {visual && asset && <Img src={source(asset.path)} style={{ width: '100%', height: '100%', objectFit: visual.fit, position: 'absolute', opacity: 0.25, transform: visual.motion === 'kenburns' ? `scale(${1 + frame / fps * 0.006})` : undefined }} />}
      <Component scene={scene} spec={spec} />
    </AbsoluteFill>
  )
}

export const DemoVideo: React.FC<{ spec: VideoSpec }> = ({ spec }) => {
  const frame = useCurrentFrame()
  const { fps, width, height } = useVideoConfig()
  const cue = spec.subtitles?.cues.find((item) => frame >= msToFrame(item.startMs, fps) && frame < msToFrame(item.endMs, fps))
  const logo = spec.theme.logo
  const voice = spec.audio?.voiceover
  const music = spec.audio?.music
  const speaking = spec.subtitles?.cues.length
    ? Boolean(cue)
    : Boolean(voice) || spec.scenes.some((scene) => scene.narration && frame >= msToFrame(scene.startMs, fps) && frame < msToFrame(scene.startMs + scene.durationMs, fps))
  const disclaimer = spec.disclaimer
  return (
    <AbsoluteFill style={{ color: spec.theme.colors.text, fontFamily: spec.theme.fontFamily, background: spec.theme.colors.background }}>
      <div style={{ position: 'absolute', width: 1080, height: 1920, transformOrigin: 'top left', transform: `scale(${width / 1080}, ${height / 1920})` }}>
      {spec.scenes.map((scene) => {
        const from = msToFrame(scene.startMs, fps)
        const duration = msToFrame(scene.startMs + scene.durationMs, fps) - from
        return <Sequence key={scene.id} from={from} durationInFrames={duration}><SceneView scene={scene} spec={spec} />{scene.narration && <Audio src={source(spec.assets[scene.narration.assetRef].path)} volume={scene.narration.volume} />}</Sequence>
      })}
      {voice && <Audio src={source(spec.assets[voice.assetRef].path)} volume={voice.volume} />}
      {music && <Audio src={source(spec.assets[music.assetRef].path)} loop volume={music.volume * (music.ducking && speaking ? 0.35 : 1)} />}
      {logo && <Img src={source(spec.assets[logo.assetRef].path)} style={{ position: 'absolute', top: 65, [logo.position === 'top-left' ? 'left' : 'right']: 65, width: 130, height: 130, objectFit: 'contain' }} />}
      {cue && <div style={{ position: 'absolute', bottom: 125, left: 80, right: 80, textAlign: 'center', background: 'rgba(0,0,0,0.75)', color: 'white', borderRadius: 20, padding: 22, fontSize: 44, fontWeight: 700 }}>{cue.text}</div>}
      {disclaimer && frame >= msToFrame(disclaimer.showAtMs, fps) && frame < msToFrame(disclaimer.showAtMs + disclaimer.durationMs, fps) && <div style={{ position: 'absolute', bottom: 35, left: 70, right: 70, textAlign: 'center', fontSize: 25 }}>{disclaimer.text}</div>}
      </div>
    </AbsoluteFill>
  )
}
