import React from 'react'
import { Composition } from 'remotion'
import { demoVideoSpec } from '@mother-baby/video-contracts'
import { DemoVideo } from './DemoVideo'

export const Root: React.FC = () => (
  <Composition
    id="infographic-v1"
    component={DemoVideo}
    defaultProps={{ spec: demoVideoSpec }}
    durationInFrames={Math.round(demoVideoSpec.output.durationMs * demoVideoSpec.output.fps / 1000)}
    fps={demoVideoSpec.output.fps}
    width={demoVideoSpec.output.width}
    height={demoVideoSpec.output.height}
    calculateMetadata={({ props }) => ({
      durationInFrames: Math.round(props.spec.output.durationMs * props.spec.output.fps / 1000),
      fps: props.spec.output.fps,
      width: props.spec.output.width,
      height: props.spec.output.height,
    })}
  />
)
