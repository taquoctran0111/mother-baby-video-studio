import React from 'react'
import { Composition } from 'remotion'
import { demoVideoSpec } from '@mother-baby/video-contracts'
import { DemoVideo } from './DemoVideo'

export const Root: React.FC = () => (
  <Composition
    id="DemoVideo"
    component={DemoVideo}
    durationInFrames={demoVideoSpec.durationInFrames}
    fps={demoVideoSpec.fps}
    width={demoVideoSpec.width}
    height={demoVideoSpec.height}
  />
)
