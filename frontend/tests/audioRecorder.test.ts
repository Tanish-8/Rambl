import assert from 'node:assert/strict'
import test from 'node:test'
import {
  createAudioRecorderController,
  describeRecorderError,
  formatRecordingElapsed,
  pickBestAudioFormat,
  type MediaRecorderConstructorLike,
  type MediaRecorderLike,
  type RecordedClip,
  type RecorderBlobEventLike,
  type RecorderEnv,
  type RecorderErrorEventLike,
  type RecorderStateSnapshot,
  type RecorderStreamLike,
  type RecorderTrackLike,
} from '../src/utils/audioRecorderCore.ts'

class FakeClock {
  currentMs = 1_000
  private nextId = 1
  private intervals = new Map<number, { fn: () => void; ms: number; nextAt: number }>()

  now = () => this.currentMs

  setInterval = (fn: () => void, ms: number): ReturnType<typeof setInterval> => {
    const id = this.nextId++
    this.intervals.set(id, { fn, ms, nextAt: this.currentMs + ms })
    return id as unknown as ReturnType<typeof setInterval>
  }

  clearInterval = (id: ReturnType<typeof setInterval>) => {
    this.intervals.delete(id as unknown as number)
  }

  advance(ms: number) {
    const target = this.currentMs + ms
    while (this.currentMs < target) {
      let nextStep = target
      for (const item of this.intervals.values()) {
        if (item.nextAt < nextStep) nextStep = item.nextAt
      }
      this.currentMs = nextStep

      for (const item of [...this.intervals.values()]) {
        if (item.nextAt <= this.currentMs) {
          item.nextAt += item.ms
          item.fn()
        }
      }
    }
  }
}

class FakeTrack implements RecorderTrackLike {
  readyState: string
  onended: ((event?: unknown) => void) | null = null
  stopCount = 0

  constructor(initialState: 'live' | 'ended' = 'live') {
    this.readyState = initialState
  }

  stop() {
    this.stopCount += 1
    this.readyState = 'ended'
  }
}

class FakeStream implements RecorderStreamLike {
  tracks: FakeTrack[]

  constructor(tracks: FakeTrack[] = [new FakeTrack('live')]) {
    this.tracks = tracks
  }

  getTracks() {
    return this.tracks
  }

  getAudioTracks() {
    return this.tracks
  }
}

interface FakeRecorderHooks {
  supportedMimes?: Set<string>
  failOptionsCtor?: boolean
  failTimesliceStart?: boolean
  emitChunkOnStop?: Blob | null
  reportedMimeType?: string
}

function makeFakeMediaRecorderClass(hooks: FakeRecorderHooks = {}) {
  const instances: FakeMediaRecorder[] = []
  const ctorCalls: Array<{ options?: { mimeType?: string } }> = []
  const startCalls: Array<number | undefined> = []

  class FakeMediaRecorder implements MediaRecorderLike {
    state = 'inactive'
    mimeType: string
    ondataavailable: ((event: RecorderBlobEventLike) => void) | null = null
    onerror: ((event: RecorderErrorEventLike) => void) | null = null
    onstop: (() => void) | null = null

    static isTypeSupported(mime: string): boolean {
      if (!hooks.supportedMimes) return true
      return hooks.supportedMimes.has(mime)
    }

    constructor(_stream: RecorderStreamLike, options?: { mimeType?: string }) {
      ctorCalls.push({ options })
      if (hooks.failOptionsCtor && options?.mimeType) {
        const err = new Error('Unsupported codec')
        err.name = 'NotSupportedError'
        throw err
      }
      this.mimeType = hooks.reportedMimeType ?? options?.mimeType ?? ''
      instances.push(this)
    }

    start(timeslice?: number) {
      startCalls.push(timeslice)
      if (hooks.failTimesliceStart && typeof timeslice === 'number') {
        const err = new Error('Timeslice rejected')
        err.name = 'NotSupportedError'
        throw err
      }
      this.state = 'recording'
    }

    stop() {
      this.state = 'inactive'
      if (hooks.emitChunkOnStop !== undefined && hooks.emitChunkOnStop !== null) {
        this.ondataavailable?.({ data: hooks.emitChunkOnStop })
      }
      this.onstop?.()
    }
  }

  return {
    Ctor: FakeMediaRecorder as unknown as MediaRecorderConstructorLike,
    instances,
    ctorCalls,
    startCalls,
  }
}

function makeBaseEnv(
  clock: FakeClock,
  overrides: Partial<RecorderEnv> = {},
): RecorderEnv {
  return {
    isSecureContext: true,
    setInterval: clock.setInterval,
    clearInterval: clock.clearInterval,
    now: clock.now,
    ...overrides,
  }
}

test('success flow: records chunks with timeslice, ticks timer, keeps stream alive until stop, emits clip', async () => {
  const clock = new FakeClock()
  const track = new FakeTrack('live')
  const stream = new FakeStream([track])
  const { Ctor, instances, ctorCalls, startCalls } = makeFakeMediaRecorderClass({
    supportedMimes: new Set(['audio/webm;codecs=opus', 'audio/webm']),
  })

  const states: RecorderStateSnapshot[] = []
  const errors: Array<string | null> = []
  const clips: RecordedClip[] = []

  const controller = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => stream,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: (s) => states.push(s),
      onError: (e) => errors.push(e),
      onClipReady: (c) => clips.push(c),
    },
  )

  await controller.start()
  assert.equal(ctorCalls.length, 1)
  assert.equal(ctorCalls[0]?.options?.mimeType, 'audio/webm;codecs=opus')
  assert.deepEqual(startCalls, [250])

  const rec = instances[0]!
  // Simulate live timer advancing and timeslice chunk arrival
  clock.advance(1_250)
  assert.equal(states.at(-1)?.isRecording, true)
  assert.equal(states.at(-1)?.elapsedMs, 1_200)

  // Stream track must STILL be live while recording
  assert.equal(track.stopCount, 0)

  rec.ondataavailable?.({ data: new Blob(['chunk-1'], { type: 'audio/webm;codecs=opus' }) })
  rec.ondataavailable?.({ data: new Blob(['chunk-2'], { type: 'audio/webm;codecs=opus' }) })

  controller.stop()

  // Clip emitted with real mimeType + matching filename, and stream cleaned up after stop
  assert.equal(clips.length, 1)
  assert.equal(clips[0]?.mimeType, 'audio/webm;codecs=opus')
  assert.equal(clips[0]?.filename, 'rambl_recording.webm')
  assert.equal(clips[0]?.blob.size, 'chunk-1chunk-2'.length)
  assert.equal(clips[0]?.durationMs, 1_250)
  assert.equal(track.stopCount, 1)
  assert.equal(states.at(-1)?.isRecording, false)
  assert.equal(states.at(-1)?.elapsedMs, 0)
  assert.deepEqual(errors, [null])
})

test('permission denied, mic busy, not found, and insecure context surface real errors', async () => {
  const clock = new FakeClock()
  const { Ctor } = makeFakeMediaRecorderClass()

  const cases: Array<{ name: string; expectedFragment: string }> = [
    { name: 'NotAllowedError', expectedFragment: 'permission was blocked' },
    { name: 'NotFoundError', expectedFragment: 'No microphone was detected' },
    { name: 'NotReadableError', expectedFragment: 'busy or unavailable' },
    { name: 'SecurityError', expectedFragment: 'HTTPS required' },
  ]

  for (const c of cases) {
    const errors: Array<string | null> = []
    const clips: RecordedClip[] = []
    const states: RecorderStateSnapshot[] = []

    const controller = createAudioRecorderController(
      makeBaseEnv(clock, {
        getUserMedia: async () => {
          const err = new Error(c.name)
          err.name = c.name
          throw err
        },
        MediaRecorder: Ctor,
      }),
      {
        onStateChange: (s) => states.push(s),
        onError: (e) => errors.push(e),
        onClipReady: (clip) => clips.push(clip),
      },
    )

    await controller.start()
    assert.equal(clips.length, 0)
    assert.equal(states.at(-1)?.isRecording, false)
    assert.equal(states.at(-1)?.isStarting, false)
    const lastError = errors.at(-1) ?? ''
    assert.match(lastError, new RegExp(c.expectedFragment, 'i'))
  }

  // Insecure context check (non-HTTPS origin)
  const insecureErrors: Array<string | null> = []
  const insecureController = createAudioRecorderController(
    makeBaseEnv(clock, {
      isSecureContext: false,
      getUserMedia: undefined,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: () => {},
      onError: (e) => insecureErrors.push(e),
      onClipReady: () => {},
    },
  )
  await insecureController.start()
  assert.match(insecureErrors.at(-1) ?? '', /HTTPS/i)
})

test('mime fallback chain: webm/opus -> webm -> mp4 -> browser default + timeslice fallback', async () => {
  // 1. Only audio/mp4 supported -> selects audio/mp4 (.m4a)
  const mp4Only = {
    isTypeSupported: (mime: string) => mime === 'audio/mp4',
  }
  assert.deepEqual(pickBestAudioFormat(mp4Only), { mime: 'audio/mp4', ext: '.m4a' })

  // 2. Nothing supported -> returns null (browser default without forcing mimeType)
  const noneSupported = {
    isTypeSupported: () => false,
  }
  assert.equal(pickBestAudioFormat(noneSupported), null)

  // 3. End-to-end with none supported: constructs MediaRecorder(stream) without options, infers chunk MIME
  const clock = new FakeClock()
  const stream = new FakeStream()
  const { Ctor, ctorCalls } = makeFakeMediaRecorderClass({
    supportedMimes: new Set(),
    reportedMimeType: '',
    emitChunkOnStop: new Blob(['mp4-bytes'], { type: 'audio/mp4' }),
  })
  const clips: RecordedClip[] = []
  const controller = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => stream,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: () => {},
      onError: () => {},
      onClipReady: (c) => clips.push(c),
    },
  )

  await controller.start()
  assert.equal(ctorCalls.length, 1)
  assert.equal(ctorCalls[0]?.options, undefined)
  controller.stop()
  assert.equal(clips.length, 1)
  assert.equal(clips[0]?.mimeType, 'audio/mp4')
  assert.equal(clips[0]?.filename, 'rambl_recording.m4a')

  // 4. Constructor with options throws & timeslice throws -> falls back to default ctor + plain start()
  const stream2 = new FakeStream()
  const fallback = makeFakeMediaRecorderClass({
    supportedMimes: new Set(['audio/webm;codecs=opus']),
    failOptionsCtor: true,
    failTimesliceStart: true,
    reportedMimeType: 'audio/webm',
    emitChunkOnStop: new Blob(['audio-ok'], { type: 'audio/webm' }),
  })
  const clips2: RecordedClip[] = []
  const controller2 = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => stream2,
      MediaRecorder: fallback.Ctor,
    }),
    {
      onStateChange: () => {},
      onError: () => {},
      onClipReady: (c) => clips2.push(c),
    },
  )

  await controller2.start()
  assert.equal(fallback.ctorCalls.length, 2)
  assert.equal(fallback.ctorCalls[0]?.options?.mimeType, 'audio/webm;codecs=opus')
  assert.equal(fallback.ctorCalls[1]?.options, undefined)
  assert.deepEqual(fallback.startCalls, [250, undefined])
  controller2.stop()
  assert.equal(clips2.length, 1)
  assert.equal(clips2[0]?.filename, 'rambl_recording.webm')
})

test('empty chunks do not emit clip and surface clear error after cleaning up stream', async () => {
  const clock = new FakeClock()
  const track = new FakeTrack('live')
  const stream = new FakeStream([track])
  const { Ctor } = makeFakeMediaRecorderClass({
    emitChunkOnStop: new Blob([], { type: 'audio/webm' }),
  })

  const errors: Array<string | null> = []
  const clips: RecordedClip[] = []

  const controller = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => stream,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: () => {},
      onError: (e) => errors.push(e),
      onClipReady: (c) => clips.push(c),
    },
  )

  await controller.start()
  controller.stop()

  assert.equal(clips.length, 0)
  assert.equal(track.stopCount, 1)
  assert.match(errors.at(-1) ?? '', /No audio was captured/i)
})

test('ended stream track rejected immediately and re-entrant start ignored while awaiting getUserMedia', async () => {
  const clock = new FakeClock()

  // Case A: Stream track already ended immediately
  const endedTrack = new FakeTrack('ended')
  const endedStream = new FakeStream([endedTrack])
  const { Ctor, instances } = makeFakeMediaRecorderClass()
  const errorsA: Array<string | null> = []

  const controllerA = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => endedStream,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: () => {},
      onError: (e) => errorsA.push(e),
      onClipReady: () => {},
    },
  )
  await controllerA.start()
  assert.equal(instances.length, 0)
  assert.match(errorsA.at(-1) ?? '', /ended immediately/i)

  // Case B: Double-tap during getUserMedia only opens one stream, and stop() while starting cancels cleanly
  let resolveGum!: (stream: RecorderStreamLike) => void
  let gumCalls = 0
  const pendingTrack = new FakeTrack('live')
  const pendingStream = new FakeStream([pendingTrack])

  const controllerB = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: () => {
        gumCalls += 1
        return new Promise<RecorderStreamLike>((resolve) => {
          resolveGum = resolve
        })
      },
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: () => {},
      onError: () => {},
      onClipReady: () => {},
    },
  )

  const p1 = controllerB.start()
  const p2 = controllerB.start()
  assert.equal(gumCalls, 1)

  controllerB.stop()
  resolveGum(pendingStream)
  await Promise.all([p1, p2])
  assert.equal(pendingTrack.stopCount, 1)
  assert.equal(instances.length, 0)

  // Sanity check error descriptor helper
  assert.match(describeRecorderError({ name: 'TrackStartError' }), /busy or unavailable/i)
})

test('recording continues past 25s with no auto-stop and ends only on manual stop', async () => {
  const clock = new FakeClock()
  const track = new FakeTrack('live')
  const stream = new FakeStream([track])
  const { Ctor, instances } = makeFakeMediaRecorderClass({
    supportedMimes: new Set(['audio/webm;codecs=opus']),
  })

  const states: RecorderStateSnapshot[] = []
  const errors: Array<string | null> = []
  const clips: RecordedClip[] = []

  const controller = createAudioRecorderController(
    makeBaseEnv(clock, {
      getUserMedia: async () => stream,
      MediaRecorder: Ctor,
    }),
    {
      onStateChange: (s) => states.push(s),
      onError: (e) => errors.push(e),
      onClipReady: (c) => clips.push(c),
    },
  )

  await controller.start()
  const rec = instances[0]!
  rec.ondataavailable?.({ data: new Blob(['long-speech'], { type: 'audio/webm;codecs=opus' }) })

  // Advance well past 25s -> must STILL be recording with no auto-stop
  clock.advance(26_000)
  assert.equal(rec.state, 'recording')
  assert.equal(states.at(-1)?.isRecording, true)
  assert.equal(states.at(-1)?.elapsedMs, 26_000)
  assert.equal(formatRecordingElapsed(states.at(-1)!.elapsedMs), '00:26')
  assert.equal(clips.length, 0)
  assert.equal(track.stopCount, 0)

  // Advance past 1 minute (65.4s) -> elapsed keeps counting up in mm:ss
  clock.advance(39_400)
  assert.equal(rec.state, 'recording')
  assert.equal(states.at(-1)?.isRecording, true)
  assert.equal(states.at(-1)?.elapsedMs, 65_400)
  assert.equal(formatRecordingElapsed(states.at(-1)!.elapsedMs), '01:05')
  assert.equal(clips.length, 0)

  // Only manual stop finishes the recording and cleans up tracks
  controller.stop()
  assert.equal(rec.state, 'inactive')
  assert.equal(clips.length, 1)
  assert.equal(clips[0]?.durationMs, 65_400)
  assert.equal(track.stopCount, 1)
  assert.equal(states.at(-1)?.isRecording, false)
  assert.deepEqual(errors, [null])
})
