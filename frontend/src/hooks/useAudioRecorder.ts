import { useCallback, useEffect, useRef, useState } from 'react'

export const MAX_RECORDING_SECONDS = 25

export interface RecordedClip {
  blob: Blob
  mimeType: string
  filename: string
  durationMs: number
}

interface UseAudioRecorderResult {
  isRecording: boolean
  isSupported: boolean
  elapsedMs: number
  recorderError: string | null
  startRecording: () => Promise<void>
  stopRecording: () => void
  clearRecorderError: () => void
}

const PREFERRED_MIME_TYPES: ReadonlyArray<{ mime: string; ext: string }> = [
  { mime: 'audio/webm;codecs=opus', ext: '.webm' },
  { mime: 'audio/webm', ext: '.webm' },
  { mime: 'audio/ogg;codecs=opus', ext: '.ogg' },
  { mime: 'audio/ogg', ext: '.ogg' },
  { mime: 'audio/mp4', ext: '.m4a' },
  { mime: 'audio/wav', ext: '.wav' },
]

function pickBestAudioFormat(): { mime: string; ext: string } {
  if (typeof MediaRecorder === 'undefined' || typeof MediaRecorder.isTypeSupported !== 'function') {
    return { mime: 'audio/webm', ext: '.webm' }
  }
  for (const candidate of PREFERRED_MIME_TYPES) {
    if (MediaRecorder.isTypeSupported(candidate.mime)) {
      return candidate
    }
  }
  return { mime: 'audio/webm', ext: '.webm' }
}

function extensionForMime(mimeType: string): string {
  const base = mimeType.split(';')[0]?.trim().toLowerCase() ?? ''
  if (base.includes('ogg')) return '.ogg'
  if (base.includes('mp4') || base.includes('m4a')) return '.m4a'
  if (base.includes('wav')) return '.wav'
  if (base.includes('mpeg') || base.includes('mp3')) return '.mp3'
  return '.webm'
}

export function useAudioRecorder(onClipReady: (clip: RecordedClip) => void): UseAudioRecorderResult {
  const [isRecording, setIsRecording] = useState(false)
  const [elapsedMs, setElapsedMs] = useState(0)
  const [recorderError, setRecorderError] = useState<string | null>(null)

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<BlobPart[]>([])
  const startedAtRef = useRef<number>(0)
  const timerIntervalRef = useRef<number | null>(null)
  const autoStopTimeoutRef = useRef<number | null>(null)
  const onClipReadyRef = useRef(onClipReady)

  useEffect(() => {
    onClipReadyRef.current = onClipReady
  }, [onClipReady])

  const isSupported =
    typeof navigator !== 'undefined' &&
    typeof navigator.mediaDevices?.getUserMedia === 'function' &&
    typeof MediaRecorder !== 'undefined'

  const cleanupTimersAndStream = useCallback(() => {
    if (timerIntervalRef.current !== null) {
      window.clearInterval(timerIntervalRef.current)
      timerIntervalRef.current = null
    }
    if (autoStopTimeoutRef.current !== null) {
      window.clearTimeout(autoStopTimeoutRef.current)
      autoStopTimeoutRef.current = null
    }
    if (streamRef.current) {
      for (const track of streamRef.current.getTracks()) {
        track.stop()
      }
      streamRef.current = null
    }
  }, [])

  const stopRecording = useCallback(() => {
    const recorder = mediaRecorderRef.current
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop()
    }
  }, [])

  const startRecording = useCallback(async () => {
    setRecorderError(null)
    if (!isSupported) {
      setRecorderError('Microphone recording is not supported in this browser. Use the text box below.')
      return
    }

    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      chunksRef.current = []

      const preferred = pickBestAudioFormat()
      let recorder: MediaRecorder
      try {
        recorder = new MediaRecorder(stream, { mimeType: preferred.mime })
      } catch {
        recorder = new MediaRecorder(stream)
      }

      mediaRecorderRef.current = recorder
      startedAtRef.current = Date.now()
      setElapsedMs(0)
      setIsRecording(true)

      recorder.ondataavailable = (event: BlobEvent) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data)
        }
      }

      recorder.onerror = () => {
        cleanupTimersAndStream()
        setIsRecording(false)
        setRecorderError('Recording stopped unexpectedly. Please try again or type below.')
      }

      recorder.onstop = () => {
        const durationMs = Math.max(0, Date.now() - startedAtRef.current)
        const actualMime = recorder.mimeType || preferred.mime || 'audio/webm'
        const ext = extensionForMime(actualMime)
        const blob = new Blob(chunksRef.current, { type: actualMime })

        chunksRef.current = []
        mediaRecorderRef.current = null
        cleanupTimersAndStream()
        setIsRecording(false)
        setElapsedMs(0)

        if (blob.size === 0) {
          setRecorderError('No audio was captured. Please try speaking again.')
          return
        }

        onClipReadyRef.current({
          blob,
          mimeType: actualMime,
          filename: `rambl_recording${ext}`,
          durationMs,
        })
      }

      recorder.start(250)

      timerIntervalRef.current = window.setInterval(() => {
        const nextElapsed = Math.min(
          MAX_RECORDING_SECONDS * 1000,
          Date.now() - startedAtRef.current,
        )
        setElapsedMs(nextElapsed)
      }, 100)

      autoStopTimeoutRef.current = window.setTimeout(() => {
        if (mediaRecorderRef.current && mediaRecorderRef.current.state !== 'inactive') {
          mediaRecorderRef.current.stop()
        }
      }, MAX_RECORDING_SECONDS * 1000)
    } catch (err) {
      cleanupTimersAndStream()
      setIsRecording(false)
      if (err instanceof DOMException && err.name === 'NotAllowedError') {
        setRecorderError('Microphone permission was denied. Allow mic access or type below.')
      } else if (err instanceof DOMException && err.name === 'NotFoundError') {
        setRecorderError('No microphone detected. You can still type your tasks below.')
      } else {
        setRecorderError('Could not access the microphone. Try again or type below.')
      }
    }
  }, [cleanupTimersAndStream, isSupported])

  useEffect(() => {
    return () => {
      const recorder = mediaRecorderRef.current
      if (recorder && recorder.state !== 'inactive') {
        recorder.onstop = null
        recorder.stop()
      }
      cleanupTimersAndStream()
    }
  }, [cleanupTimersAndStream])

  return {
    isRecording,
    isSupported,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError: () => setRecorderError(null),
  }
}
