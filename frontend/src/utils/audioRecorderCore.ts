export const MAX_RECORDING_SECONDS = 25
export const TIMESLICE_MS = 250
export const TIMER_TICK_MS = 100

export interface RecordedClip {
  blob: Blob
  mimeType: string
  filename: string
  durationMs: number
}

export interface AudioFormatCandidate {
  mime: string
  ext: string
}

export const PREFERRED_MIME_TYPES: ReadonlyArray<AudioFormatCandidate> = [
  { mime: 'audio/webm;codecs=opus', ext: '.webm' },
  { mime: 'audio/webm', ext: '.webm' },
  { mime: 'audio/mp4', ext: '.m4a' },
  { mime: 'audio/ogg;codecs=opus', ext: '.ogg' },
  { mime: 'audio/ogg', ext: '.ogg' },
]

export interface RecorderTrackLike {
  readyState?: string
  onended: ((event?: unknown) => void) | null
  stop: () => void
}

export interface RecorderStreamLike {
  getTracks: () => RecorderTrackLike[]
  getAudioTracks?: () => RecorderTrackLike[]
}

export interface RecorderBlobEventLike {
  data?: Blob | null
}

export interface RecorderErrorEventLike {
  error?: unknown
}

export interface MediaRecorderLike {
  state: string
  mimeType?: string
  ondataavailable: ((event: RecorderBlobEventLike) => void) | null
  onerror: ((event: RecorderErrorEventLike) => void) | null
  onstop: (() => void) | null
  start: (timeslice?: number) => void
  stop: () => void
  requestData?: () => void
}

export interface MediaRecorderConstructorLike {
  new (stream: RecorderStreamLike, options?: { mimeType?: string }): MediaRecorderLike
  isTypeSupported?: (mimeType: string) => boolean
}

export interface RecorderEnv {
  isSecureContext?: boolean
  getUserMedia?: (constraints: { audio: boolean }) => Promise<RecorderStreamLike>
  MediaRecorder?: MediaRecorderConstructorLike
  setInterval: (fn: () => void, ms: number) => ReturnType<typeof setInterval>
  clearInterval: (id: ReturnType<typeof setInterval>) => void
  setTimeout: (fn: () => void, ms: number) => ReturnType<typeof setTimeout>
  clearTimeout: (id: ReturnType<typeof setTimeout>) => void
  now: () => number
}

export interface RecorderSupportResult {
  supported: boolean
  reason: string | null
}

export interface RecorderStateSnapshot {
  isStarting: boolean
  isRecording: boolean
  elapsedMs: number
}

export interface AudioRecorderCallbacks {
  onStateChange: (next: RecorderStateSnapshot) => void
  onError: (message: string | null) => void
  onClipReady: (clip: RecordedClip) => void
}

export interface AudioRecorderController {
  start: () => Promise<void>
  stop: () => void
  dispose: () => void
}

export function getDefaultBrowserRecorderEnv(): RecorderEnv {
  const hasMediaDevices =
    typeof navigator !== 'undefined' &&
    typeof navigator.mediaDevices?.getUserMedia === 'function'
  const mediaRecorderCtor =
    typeof globalThis.MediaRecorder !== 'undefined'
      ? (globalThis.MediaRecorder as unknown as MediaRecorderConstructorLike)
      : undefined
  const secure =
    typeof globalThis.isSecureContext === 'boolean' ? globalThis.isSecureContext : true

  return {
    isSecureContext: secure,
    getUserMedia: hasMediaDevices
      ? (constraints) =>
          navigator.mediaDevices.getUserMedia(constraints) as unknown as Promise<RecorderStreamLike>
      : undefined,
    MediaRecorder: mediaRecorderCtor,
    setInterval: (fn, ms) => globalThis.setInterval(fn, ms),
    clearInterval: (id) => globalThis.clearInterval(id),
    setTimeout: (fn, ms) => globalThis.setTimeout(fn, ms),
    clearTimeout: (id) => globalThis.clearTimeout(id),
    now: () => Date.now(),
  }
}

export function checkRecorderSupport(env: Pick<RecorderEnv, 'isSecureContext' | 'getUserMedia' | 'MediaRecorder'>): RecorderSupportResult {
  if (env.isSecureContext === false) {
    return {
      supported: false,
      reason:
        'Microphone access requires HTTPS (or localhost). Open Rambl over HTTPS or use the text box below.',
    }
  }
  if (typeof env.getUserMedia !== 'function') {
    return {
      supported: false,
      reason:
        'Microphone access is unavailable in this browser. Allow mic support or use the text box below.',
    }
  }
  if (typeof env.MediaRecorder !== 'function') {
    return {
      supported: false,
      reason:
        'Voice recording (MediaRecorder) is not supported in this browser. Use the text box below.',
    }
  }
  return { supported: true, reason: null }
}

export function pickBestAudioFormat(
  ctor?: Pick<MediaRecorderConstructorLike, 'isTypeSupported'>,
): AudioFormatCandidate | null {
  if (!ctor || typeof ctor.isTypeSupported !== 'function') {
    return null
  }
  for (const candidate of PREFERRED_MIME_TYPES) {
    try {
      if (ctor.isTypeSupported(candidate.mime)) {
        return candidate
      }
    } catch {
      // Ignore browser-specific errors from codec queries and keep checking fallbacks.
    }
  }
  return null
}

export function extensionForMime(mimeType: string): string {
  const base = mimeType.split(';')[0]?.trim().toLowerCase() ?? ''
  if (base.includes('ogg')) return '.ogg'
  if (base.includes('mp4') || base.includes('m4a') || base.includes('aac')) return '.m4a'
  if (base.includes('wav')) return '.wav'
  if (base.includes('mpeg') || base.includes('mp3')) return '.mp3'
  return '.webm'
}

export function resolveClipMimeType(
  recorderMime?: string | null,
  firstChunkMime?: string | null,
  preferredMime?: string | null,
): string {
  for (const candidate of [recorderMime, firstChunkMime, preferredMime]) {
    const trimmed = typeof candidate === 'string' ? candidate.trim() : ''
    if (trimmed && trimmed.toLowerCase().startsWith('audio/')) {
      return trimmed
    }
  }
  return 'audio/webm'
}

function getErrorName(err: unknown): string {
  if (err && typeof err === 'object' && 'name' in err) {
    const raw = (err as { name?: unknown }).name
    if (typeof raw === 'string') return raw
  }
  return ''
}

export function describeRecorderError(err: unknown): string {
  const name = getErrorName(err)
  if (name === 'NotAllowedError' || name === 'PermissionDeniedError') {
    return 'Microphone permission was blocked. Allow microphone access in your browser site settings and try again, or type below.'
  }
  if (name === 'SecurityError') {
    return 'Microphone access was blocked by browser security policy (HTTPS required). Open Rambl over HTTPS or type below.'
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return 'No microphone was detected on this device. Connect a mic or type below.'
  }
  if (name === 'NotReadableError' || name === 'TrackStartError') {
    return 'Your microphone is busy or unavailable — another app or tab may be using it. Close it and try again, or type below.'
  }
  if (name === 'AbortError') {
    return 'Microphone startup was interrupted. Tap the mic to try again, or type below.'
  }
  if (name === 'OverconstrainedError' || name === 'ConstraintNotSatisfiedError') {
    return 'Your microphone does not support the requested audio settings. Try again or type below.'
  }
  if (name === 'NotSupportedError') {
    return 'This browser could not record audio in a supported format. Try updating your browser or type below.'
  }
  if (name === 'InvalidStateError') {
    return 'Recorder was not ready. Tap the mic again to start a fresh recording.'
  }
  if (name) {
    return `Could not start microphone recording (${name}). Check your mic settings or type below.`
  }
  return 'Could not start microphone recording. Check your mic settings or type below.'
}

function stopStreamTracks(stream: RecorderStreamLike | null): void {
  if (!stream) return
  for (const track of stream.getTracks()) {
    track.onended = null
    try {
      track.stop()
    } catch {
      // Ignore already-stopped track errors.
    }
  }
}

export function createAudioRecorderController(
  env: RecorderEnv,
  callbacks: AudioRecorderCallbacks,
): AudioRecorderController {
  let phase: 'idle' | 'starting' | 'recording' = 'idle'
  let disposed = false
  let cancelRequested = false
  let stoppingByUser = false
  let trackEndedUnexpectedly = false

  let activeRecorder: MediaRecorderLike | null = null
  let activeStream: RecorderStreamLike | null = null
  let chunks: Blob[] = []
  let firstChunkMime = ''
  let startedAt = 0
  let timerIntervalId: ReturnType<typeof setInterval> | null = null
  let autoStopTimeoutId: ReturnType<typeof setTimeout> | null = null

  function emitState(isStarting: boolean, isRecording: boolean, elapsedMs: number) {
    if (disposed) return
    callbacks.onStateChange({ isStarting, isRecording, elapsedMs })
  }

  function emitError(message: string | null) {
    if (disposed) return
    callbacks.onError(message)
  }

  function clearTimers() {
    if (timerIntervalId !== null) {
      env.clearInterval(timerIntervalId)
      timerIntervalId = null
    }
    if (autoStopTimeoutId !== null) {
      env.clearTimeout(autoStopTimeoutId)
      autoStopTimeoutId = null
    }
  }

  function resetToIdle(stopTracks: boolean) {
    clearTimers()
    activeRecorder = null
    chunks = []
    firstChunkMime = ''
    stoppingByUser = false
    trackEndedUnexpectedly = false
    cancelRequested = false
    if (stopTracks) {
      stopStreamTracks(activeStream)
      activeStream = null
    }
    phase = 'idle'
    emitState(false, false, 0)
  }

  function disarmRecorder(recorder: MediaRecorderLike | null) {
    if (!recorder) return
    recorder.ondataavailable = null
    recorder.onerror = null
    recorder.onstop = null
  }

  async function start(): Promise<void> {
    if (disposed || phase !== 'idle') {
      return
    }

    emitError(null)
    const support = checkRecorderSupport(env)
    if (!support.supported) {
      emitError(support.reason)
      return
    }

    phase = 'starting'
    cancelRequested = false
    emitState(true, false, 0)

    let stream: RecorderStreamLike
    try {
      stream = await env.getUserMedia!({ audio: true })
    } catch (err) {
      resetToIdle(true)
      emitError(describeRecorderError(err))
      return
    }

    if (disposed || cancelRequested) {
      stopStreamTracks(stream)
      resetToIdle(false)
      return
    }

    const audioTracks =
      typeof stream.getAudioTracks === 'function' ? stream.getAudioTracks() : stream.getTracks()
    const hasLiveTrack =
      audioTracks.length > 0 && audioTracks.some((track) => track.readyState !== 'ended')
    if (!hasLiveTrack) {
      stopStreamTracks(stream)
      resetToIdle(false)
      emitError(
        'Microphone track ended immediately. Check that your mic is connected and not muted, then try again — or type below.',
      )
      return
    }

    activeStream = stream
    chunks = []
    firstChunkMime = ''
    stoppingByUser = false
    trackEndedUnexpectedly = false

    const MediaRecorderCtor = env.MediaRecorder!
    const preferred = pickBestAudioFormat(MediaRecorderCtor)

    const attempts: ReadonlyArray<{ mime: string | null; useOptions: boolean }> = preferred
      ? [
          { mime: preferred.mime, useOptions: true },
          { mime: null, useOptions: false },
        ]
      : [{ mime: null, useOptions: false }]

    let startedRecorder: MediaRecorderLike | null = null
    let lastError: unknown = null

    for (const attempt of attempts) {
      let candidate: MediaRecorderLike
      try {
        candidate =
          attempt.useOptions && attempt.mime
            ? new MediaRecorderCtor(stream, { mimeType: attempt.mime })
            : new MediaRecorderCtor(stream)
      } catch (err) {
        lastError = err
        continue
      }

      const candidatePreferredMime = attempt.mime

      candidate.ondataavailable = (event: RecorderBlobEventLike) => {
        if (event.data && event.data.size > 0) {
          if (!firstChunkMime && event.data.type) {
            firstChunkMime = event.data.type
          }
          chunks.push(event.data)
        }
      }

      candidate.onerror = (event: RecorderErrorEventLike) => {
        disarmRecorder(candidate)
        resetToIdle(true)
        const errorDetail = event?.error ? describeRecorderError(event.error) : null
        emitError(
          errorDetail ?? 'Recording stopped unexpectedly. Please try again or type below.',
        )
      }

      candidate.onstop = () => {
        disarmRecorder(candidate)
        const durationMs = Math.max(0, env.now() - startedAt)
        const collectedChunks = chunks
        const capturedChunkMime = firstChunkMime
        const endedAbruptly = trackEndedUnexpectedly
        const actualMime = resolveClipMimeType(
          candidate.mimeType,
          capturedChunkMime,
          candidatePreferredMime,
        )
        const ext = extensionForMime(actualMime)
        const blob = new Blob(collectedChunks, { type: actualMime })

        // Keep stream alive until chunks are assembled, then clean up tracks & timers.
        resetToIdle(true)

        if (disposed) return

        if (blob.size === 0) {
          emitError(
            endedAbruptly
              ? 'Microphone disconnected before any audio was captured. Check your mic and try again, or type below.'
              : 'No audio was captured. Check your mic input and try speaking again, or type below.',
          )
          return
        }

        callbacks.onClipReady({
          blob,
          mimeType: actualMime,
          filename: `rambl_recording${ext}`,
          durationMs,
        })
      }

      try {
        candidate.start(TIMESLICE_MS)
        startedRecorder = candidate
        break
      } catch (timesliceErr) {
        lastError = timesliceErr
        if (candidate.state === 'inactive') {
          try {
            candidate.start()
            startedRecorder = candidate
            break
          } catch (plainErr) {
            lastError = plainErr
          }
        }
        disarmRecorder(candidate)
      }
    }

    if (!startedRecorder) {
      resetToIdle(true)
      emitError(describeRecorderError(lastError))
      return
    }

    activeRecorder = startedRecorder
    startedAt = env.now()
    phase = 'recording'
    emitState(false, true, 0)

    for (const track of audioTracks) {
      track.onended = () => {
        if (phase !== 'recording' || stoppingByUser) return
        trackEndedUnexpectedly = true
        const rec = activeRecorder
        if (rec && rec.state !== 'inactive') {
          try {
            rec.stop()
            return
          } catch {
            // Fall through to clean reset if recorder is already unusable.
          }
        }
        disarmRecorder(rec)
        resetToIdle(true)
        emitError(
          'Microphone disconnected while recording. Check your mic and try again, or type below.',
        )
      }
    }

    timerIntervalId = env.setInterval(() => {
      if (phase !== 'recording') return
      const nextElapsed = Math.min(
        MAX_RECORDING_SECONDS * 1000,
        Math.max(0, env.now() - startedAt),
      )
      emitState(false, true, nextElapsed)
    }, TIMER_TICK_MS)

    autoStopTimeoutId = env.setTimeout(() => {
      stop()
    }, MAX_RECORDING_SECONDS * 1000)
  }

  function stop(): void {
    if (phase === 'starting') {
      cancelRequested = true
      return
    }
    if (phase !== 'recording') {
      return
    }
    stoppingByUser = true
    clearTimers()
    const recorder = activeRecorder
    if (recorder && recorder.state !== 'inactive') {
      try {
        recorder.stop()
      } catch (err) {
        disarmRecorder(recorder)
        resetToIdle(true)
        emitError(describeRecorderError(err))
      }
    } else {
      resetToIdle(true)
    }
  }

  function dispose(): void {
    disposed = true
    cancelRequested = true
    stoppingByUser = true
    clearTimers()
    const recorder = activeRecorder
    disarmRecorder(recorder)
    if (recorder && recorder.state !== 'inactive') {
      try {
        recorder.stop()
      } catch {
        // Ignore teardown errors on unmount.
      }
    }
    activeRecorder = null
    stopStreamTracks(activeStream)
    activeStream = null
    chunks = []
    phase = 'idle'
  }

  return { start, stop, dispose }
}
