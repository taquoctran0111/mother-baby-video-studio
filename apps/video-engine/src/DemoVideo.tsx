import React from 'react'
import { AbsoluteFill, interpolate, useCurrentFrame, useVideoConfig } from 'remotion'
import { designTokens } from '@mother-baby/design-tokens'

export const DemoVideo: React.FC = () => {
  const frame = useCurrentFrame()
  const { durationInFrames, fps } = useVideoConfig()
  const progress = interpolate(frame, [0, durationInFrames], [0, 1], {
    extrapolateLeft: 'clamp',
    extrapolateRight: 'clamp',
  })

  return (
    <AbsoluteFill
      style={{
        background: `linear-gradient(135deg, ${designTokens.color.primary}, ${designTokens.color.secondary})`,
        alignItems: 'center',
        justifyContent: 'center',
        color: 'white',
        fontFamily: 'Inter, Arial, sans-serif',
      }}
    >
      <div style={{ textAlign: 'center', transform: `scale(${0.9 + progress * 0.1})` }}>
        <div style={{ fontSize: 92, fontWeight: 800 }}>MẸ &amp; BÉ</div>
        <div style={{ fontSize: 52, marginTop: 32 }}>Thông tin sức khỏe trực quan</div>
        <div style={{ fontSize: 28, marginTop: 72, opacity: 0.9 }}>
          {Math.round(frame / fps)} giây
        </div>
      </div>
    </AbsoluteFill>
  )
}
