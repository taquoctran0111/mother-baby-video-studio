import { execFileSync } from 'node:child_process'

const file = process.argv[2]
if (!file) throw new Error('Provide the rendered MP4 path')
const metadata = JSON.parse(execFileSync('ffprobe', [
  '-v', 'error', '-show_streams', '-show_format', '-of', 'json', file,
], { encoding: 'utf8' }))
const video = metadata.streams.find((stream) => stream.codec_type === 'video')
const audio = metadata.streams.find((stream) => stream.codec_type === 'audio')
if (
  video?.codec_name !== 'h264' || video.width !== 1080 || video.height !== 1920 ||
  video.r_frame_rate !== '30/1' || audio?.codec_name !== 'aac' ||
  Math.abs(Number(metadata.format.duration) - 1) > 0.1
) throw new Error('Smoke MP4 does not match the video contract')
console.log('Smoke MP4: H.264 1080x1920, 30 fps, AAC, 1 second')
