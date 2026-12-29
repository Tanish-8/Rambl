import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  checkRecorderSupport,
  createAudioRecorderController,
  formatRecordingElapsed,
  getDefaultBrowserRecorderEnv,
  type AudioRecorderController,
  type RecordedClip,
} from '../utils/audioRecorderCore'

export { formatRecordingElapsed, type RecordedClip }

interface UseAudioRecorderResult {
  isStarting: boolean
  isRecording: boolean
  isSupported: boolean
  elapsedMs: number
  recorderError: string | null
  startRecording: () => Promise<void>
  stopRecording: () => void
  clearRecorderError: () => void
}

export function useAudioRecorder(onClipReady: (clip: RecordedClip) => void): UseAudioRecorderResult {
  const [isStarting, setIsStarting] = useState(false)
  const [isRecording, setIsRecording] = useState(false)
  const [elapsedMs, setElapsedMs] = useState(0)
  const [recorderError, setRecorderError] = useState<string | null>(null)

  const onClipReadyRef = useRef(onClipReady)
  const controllerRef = useRef<AudioRecorderController | null>(null)

  useEffect(() => {
    onClipReadyRef.current = onClipReady
  }, [onClipReady])

  const isSupported = useMemo(
    () => checkRecorderSupport(getDefaultBrowserRecorderEnv()).supported,
    [],
  )

  const getController = useCallback((): AudioRecorderController => {
    if (!controllerRef.current) {
      controllerRef.current = createAudioRecorderController(getDefaultBrowserRecorderEnv(), {
        onStateChange: (next) => {
          setIsStarting(next.isStarting)
          setIsRecording(next.isRecording)
          setElapsedMs(next.elapsedMs)
        },
        onError: (message) => {
          setRecorderError(message)
        },
        onClipReady: (clip) => {
          onClipReadyRef.current(clip)
        },
      })
    }
    return controllerRef.current
  }, [])

  const startRecording = useCallback(async () => {
    await getController().start()
  }, [getController])

  const stopRecording = useCallback(() => {
    controllerRef.current?.stop()
  }, [])

  const clearRecorderError = useCallback(() => {
    setRecorderError(null)
  }, [])

  useEffect(() => {
    return () => {
      controllerRef.current?.dispose()
      controllerRef.current = null
    }
  }, [])

  return {
    isStarting,
    isRecording,
    isSupported,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError,
  }
}
