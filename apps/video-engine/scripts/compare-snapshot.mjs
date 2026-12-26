import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'

const engine = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..')
const expected = path.resolve(engine, '../../packages/video-contracts/fixtures/vietnamese-frame.png')
const actual = process.argv[2]
if (!actual) throw new Error('Provide the rendered PNG path')

function pixels(file) {
  return execFileSync('ffmpeg', [
    '-v', 'error', '-i', file, '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', 'pipe:1',
  ], { maxBuffer: 8 * 1024 * 1024 })
}

const reference = pixels(expected)
const result = pixels(actual)
if (reference.length !== 1080 * 1920 * 3 || result.length !== reference.length) {
  throw new Error('Vietnamese snapshot dimensions do not match')
}
let changed = 0
for (let index = 0; index < reference.length; index += 3) {
  if ([0, 1, 2].some((offset) => Math.abs(reference[index + offset] - result[index + offset]) > 20)) {
    changed++
  }
}
if (changed > 100) throw new Error(`Vietnamese snapshot differs at ${changed} pixels`)
console.log(`Vietnamese snapshot matches (${changed} changed pixels)`)
