import { lazy, Suspense, useCallback, useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  Bell,
  BellRing,
  Check,
  Clock,
  Globe,
  LayoutGrid,
  Loader2,
  LogOut,
  Mic,
  RefreshCw,
  RotateCcw,
  SlidersHorizontal,
  Square,
  Target,
  User,
  UserCheck,
  Volume2,
  VolumeX,
  X,
} from 'lucide-react'
import { MotionConfig, motion } from 'motion/react'
import {
  ApiRequestError,
  base64ToAudioUrl,
  cancelFamilyCapture,
  cancelKhataCapture,
  claimUnassignedTask,
  clearDoneGroceries,
  confirmFamilyCapture,
  confirmKhataCapture,
  createGroceryItem,
  createLedgerEntry,
  deleteGoal,
  deleteGroceryItem,
  deleteLedgerEntry,
  deleteTask,
  draftDuesReminder,
  fetchBriefing,
  fetchDigest,
  fetchFamilyMembers,
  fetchGoals,
  fetchGroceryItems,
  fetchHealth,
  fetchLedger,
  fetchProfiles,
  fetchTasks,
  markTaskCantDo,
  submitTextTasks,
  toggleGroceryDone,
  toggleTaskDone,
  undoKhataEntries,
  updateGoalStatus,
  updateTaskReminder,
  uploadVoiceTasks,
} from './api'
import { BriefingPanel } from './components/BriefingPanel'
import { CaptureDock } from './components/CaptureDock'
import { ExitWorkspaceDialog } from './components/ExitWorkspaceDialog'
import { FamilyMembersBar } from './components/FamilyMembersBar'
import { GoalsPanel } from './components/GoalsPanel'
import { GroceryPanel } from './components/GroceryPanel'
import { KhataPanel } from './components/KhataPanel'
import { TaskBoard } from './components/TaskBoard'
import {
  type HomeSectionKey,
  WorkspaceSidebar,
  type WorkspaceView,
} from './components/WorkspaceSidebar'

const AdminPanel = lazy(() => import('./components/AdminPanel'))
const DemoPage = lazy(() => import('./components/DemoPage'))
const FamilyJoinPage = lazy(() => import('./components/FamilyJoinPage'))
const HowItWorksPage = lazy(() => import('./components/HowItWorksPage'))
const LandingPage = lazy(() => import('./components/LandingPage'))
const LanguagesPage = lazy(() => import('./components/LanguagesPage'))
const OnboardingFlow = lazy(() => import('./components/OnboardingFlow'))
const PrivacyPage = lazy(() => import('./components/PrivacyPage'))
const SettingsPage = lazy(() => import('./components/SettingsPage'))
const UpdatesPage = lazy(() => import('./components/UpdatesPage'))
import { type RecordedClip, useAudioRecorder } from './hooks/useAudioRecorder'
import { useFamilyNotifications } from './hooks/useFamilyNotifications'
import { useReminderNotifications } from './hooks/useReminderNotifications'
import type {
  BriefingResponse,
  DocumentConfirmResponse,
  DuesReminderDraftResponse,
  FamilyCaptureProposal,
  FamilyInviteJoinResponse,
  FamilyMember,
  Goal,
  GoalStatus,
  GroceryItem,
  KhataCaptureProposal,
  LanguageMix,
  LedgerEntry,
  LedgerKind,
  LedgerSummary,
  MemberNotification,
  Profile,
  ProfileKind,
  Task,
  VoiceTasksResponse,
} from './types'
import { FAMILY_ROLE_LABELS } from './utils/family'
import { formatLanguageLabel } from './utils/languages'
import {
  type MarketingPage,
  readMarketingPageFromHash,
  writeMarketingPageHash,
} from './utils/marketingNav'

const ACTIVE_PROFILE_STORAGE = 'rambl.activeProfileId'
const FAMILY_MEMBER_STORAGE = 'rambl.familyMemberId'

function readJoinTokenFromPath(): string | null {
  if (typeof window === 'undefined') return null
  const match = window.location.pathname.match(/^\/join\/([A-Za-z0-9_-]{16,128})\/?$/)
  return match ? match[1] : null
}

function readStoredFamilyMemberId(): number | null {
  try {
    const saved = window.localStorage.getItem(FAMILY_MEMBER_STORAGE)
    if (!saved) return null
    const parsed = Number.parseInt(saved, 10)
    return Number.isFinite(parsed) && parsed > 0 ? parsed : null
  } catch {
    return null
  }
}

function writeStoredFamilyMemberId(memberId: number | null): void {
  try {
    if (memberId !== null) {
      window.localStorage.setItem(FAMILY_MEMBER_STORAGE, String(memberId))
    } else {
      window.localStorage.removeItem(FAMILY_MEMBER_STORAGE)
    }
  } catch {
    // Ignore storage write issues.
  }
}

const EMPTY_LEDGER_SUMMARY: LedgerSummary = {
  today_sales_inr: 0,
  yesterday_sales_inr: 0,
  today_expenses_inr: 0,
  total_udhaar_outstanding_inr: 0,
  udhaar_by_party: [],
}

const KIND_LABELS: Record<ProfileKind, string> = {
  business: 'Business',
  student: 'Student',
  family: 'Family',
}

interface LastCaptureState {
  transcript: string
  languageCode: string | null
  confirmationText: string
  audioBase64: string | null
  audioMimeType: string
  fallbackUsed: boolean
  ttsWarning: string | null
  intentLabel: string | null
  unmatchedAssignees: string[]
  source: 'voice' | 'text'
}

interface DigestBannerState {
  text: string
  audioBase64: string | null
  audioMimeType: string
  cached: boolean
}

interface KhataUndoToastState {
  profileId: string
  entryIds: number[]
  message: string
}

function formatSavedKhataSummary(entries: LedgerEntry[]): string {
  if (entries.length === 1) {
    const e = entries[0]
    const amt = `₹${e.amount_inr.toLocaleString('en-IN')}`
    if (e.kind === 'sale') {
      return `Saved Sale ${amt}`
    }
    if (e.kind === 'expense') {
      return `Saved Expense ${amt}`
    }
    if (e.kind === 'udhaar_given') {
      return e.party_name
        ? `Saved Udhaar given: ${e.party_name} ${amt}`
        : `Saved Udhaar given ${amt}`
    }
    return e.party_name
      ? `Saved Udhaar received: ${e.party_name} ${amt}`
      : `Saved Udhaar received ${amt}`
  }
  return `Saved ${entries.length} khata entries`
}

function getTimeGreeting(): string {
  const hour = new Date().getHours()
  if (hour >= 5 && hour < 12) return 'Good morning'
  if (hour >= 12 && hour < 17) return 'Good afternoon'
  return 'Good evening'
}

function readWorkspaceViewFromHash(): WorkspaceView {
  if (typeof window === 'undefined') return 'home'
  const h = window.location.hash.trim().toLowerCase()
  if (h === '#settings') return 'settings'
  if (h === '#updates') return 'updates'
  return 'home'
}

function writeWorkspaceViewHash(view: WorkspaceView): void {
  if (typeof window === 'undefined') return
  if (view === 'settings' || view === 'updates') {
    const target = `#${view}`
    if (window.location.hash.toLowerCase() !== target) {
      window.location.hash = target
    }
  } else if (window.location.hash) {
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}`)
  }
}

function readStoredActiveProfileId(): string | null {
  try {
    const saved = window.localStorage.getItem(ACTIVE_PROFILE_STORAGE)
    if (saved && saved.trim()) {
      return saved.trim()
    }
  } catch {
    // Ignore storage read issues.
  }
  return null
}

function writeStoredActiveProfileId(profileId: string | null): void {
  try {
    if (profileId) {
      window.localStorage.setItem(ACTIVE_PROFILE_STORAGE, profileId)
    } else {
      window.localStorage.removeItem(ACTIVE_PROFILE_STORAGE)
    }
  } catch {
    // Ignore storage write issues.
  }
}

export default function App() {
  const [joinToken, setJoinToken] = useState<string | null>(() => readJoinTokenFromPath())
  const [bootState, setBootState] = useState<'loading' | 'ready' | 'error'>('loading')
  const [bootError, setBootError] = useState<string | null>(null)
  const [bootAttempt, setBootAttempt] = useState(0)

  const [profiles, setProfiles] = useState<Profile[]>([])
  const [activeProfileId, setActiveProfileId] = useState<string | null>(null)
  const [showAdmin, setShowAdmin] = useState(false)
  const [workspaceView, setWorkspaceView] = useState<WorkspaceView>(() =>
    readWorkspaceViewFromHash(),
  )
  const [activeHomeSection, setActiveHomeSection] = useState<HomeSectionKey>('home')
  const [settingsFocusSection, setSettingsFocusSection] = useState<'language' | null>(null)
  const [showExitDialog, setShowExitDialog] = useState(false)
  const [marketingPage, setMarketingPage] = useState<MarketingPage>(() =>
    readMarketingPageFromHash(),
  )
  const [showOnboarding, setShowOnboarding] = useState(false)
  const [onboardingInitLang, setOnboardingInitLang] = useState<LanguageMix>('te-en')
  const [onboardingInitStep, setOnboardingInitStep] = useState<1 | 2>(1)

  const navigateMarketingPage = useCallback((page: MarketingPage) => {
    setShowOnboarding(false)
    setMarketingPage(page)
    writeMarketingPageHash(page)
  }, [])

  useEffect(() => {
    function syncFromLocation() {
      setMarketingPage(readMarketingPageFromHash())
      setWorkspaceView(readWorkspaceViewFromHash())
      setShowOnboarding(false)
    }
    window.addEventListener('hashchange', syncFromLocation)
    window.addEventListener('popstate', syncFromLocation)
    return () => {
      window.removeEventListener('hashchange', syncFromLocation)
      window.removeEventListener('popstate', syncFromLocation)
    }
  }, [])
  const [demoMode, setDemoMode] = useState(false)
  const [spaceReloadToken, setSpaceReloadToken] = useState(0)

  const [tasks, setTasks] = useState<Task[]>([])
  const [isLoadingTasks, setIsLoadingTasks] = useState(false)

  const [goals, setGoals] = useState<Goal[]>([])
  const [isLoadingGoals, setIsLoadingGoals] = useState(false)
  const [pendingGoalIds, setPendingGoalIds] = useState<Set<number>>(new Set())

  const [ledgerEntries, setLedgerEntries] = useState<LedgerEntry[]>([])
  const [ledgerSummary, setLedgerSummary] = useState<LedgerSummary>(EMPTY_LEDGER_SUMMARY)
  const [isLoadingLedger, setIsLoadingLedger] = useState(false)

  // Family space state
  const [familyMembers, setFamilyMembers] = useState<FamilyMember[]>([])
  const [currentMemberId, setCurrentMemberId] = useState<number | null>(() =>
    readStoredFamilyMemberId(),
  )
  const [selectedMemberFilterId, setSelectedMemberFilterId] = useState<number | null>(null)
  const [groceryItems, setGroceryItems] = useState<GroceryItem[]>([])
  const [isLoadingGrocery, setIsLoadingGrocery] = useState(false)
  const [joinWelcomeToast, setJoinWelcomeToast] = useState<string | null>(null)
  const [pendingFamilyProposal, setPendingFamilyProposal] =
    useState<FamilyCaptureProposal | null>(null)
  const [isConfirmingFamilyProposal, setIsConfirmingFamilyProposal] = useState(false)
  const [pendingKhataProposal, setPendingKhataProposal] =
    useState<KhataCaptureProposal | null>(null)
  const [isConfirmingKhataProposal, setIsConfirmingKhataProposal] = useState(false)
  const [khataUndoToast, setKhataUndoToast] = useState<KhataUndoToastState | null>(null)
  const [isUndoingKhata, setIsUndoingKhata] = useState(false)
  const khataUndoTimerRef = useRef<number | null>(null)
  const [highlightedTaskId, setHighlightedTaskId] = useState<number | null>(null)
  const highlightTimerRef = useRef<number | null>(null)

  const [isProcessing, setIsProcessing] = useState(false)
  const [isDigestLoading, setIsDigestLoading] = useState(false)
  const [isBriefingLoading, setIsBriefingLoading] = useState(false)
  const [briefingError, setBriefingError] = useState<string | null>(null)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)
  const [pendingTaskIds, setPendingTaskIds] = useState<Set<number>>(new Set())

  const [lastCapture, setLastCapture] = useState<LastCaptureState | null>(null)
  const [digestBanner, setDigestBanner] = useState<DigestBannerState | null>(null)
  const [briefingData, setBriefingData] = useState<BriefingResponse | null>(null)

  const [activeAudioKind, setActiveAudioKind] = useState<
    'confirmation' | 'digest' | 'briefing' | null
  >(null)
  const [segmentIndex, setSegmentIndex] = useState(0)
  const [segmentTotal, setSegmentTotal] = useState(0)
  const [autoplayBlocked, setAutoplayBlocked] = useState(false)

  const audioRef = useRef<HTMLAudioElement | null>(null)
  const audioUrlRef = useRef<string | null>(null)
  const playbackRunIdRef = useRef(0)

  const activeProfile =
    activeProfileId !== null
      ? (profiles.find((p) => p.id === activeProfileId) ?? null)
      : null

  const isFamilySpace = activeProfile?.kind === 'family'
  const isBusinessSpace = activeProfile?.kind === 'business'
  const currentMember =
    isFamilySpace && currentMemberId !== null
      ? (familyMembers.find((m) => m.id === currentMemberId) ?? null)
      : null
  const activeMemberId = currentMember?.id ?? null

  const { permission: notificationPermission, enableReminders } = useReminderNotifications(tasks, {
    isFamilySpace,
    currentMemberId: activeMemberId,
  })

  const syncFamilySpace = useCallback(async () => {
    if (!activeProfileId || !isFamilySpace) return
    try {
      const [latestTasks, latestGroceries, latestMembers, latestGoals] = await Promise.all([
        fetchTasks(activeProfileId),
        fetchGroceryItems(activeProfileId),
        fetchFamilyMembers(activeProfileId),
        fetchGoals(activeProfileId),
      ])
      setTasks(latestTasks)
      setGroceryItems(latestGroceries)
      setFamilyMembers(latestMembers)
      setGoals(latestGoals)
    } catch {
      // Background sync failure should never interrupt the dashboard.
    }
  }, [activeProfileId, isFamilySpace])

  const {
    notifications: familyNotifications,
    unreadNotifications,
    speakAlerts,
    toggleSpeakAlerts,
    markRead: handleMarkNotificationRead,
  } = useFamilyNotifications(
    activeProfileId,
    activeMemberId,
    Boolean(isFamilySpace && !showAdmin && workspaceView !== 'admin' && !joinToken),
    syncFamilySpace,
  )

  const stopAudio = useCallback(() => {
    playbackRunIdRef.current += 1
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.onended = null
      audioRef.current.onerror = null
      audioRef.current = null
    }
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current)
      audioUrlRef.current = null
    }
    setActiveAudioKind(null)
    setSegmentIndex(0)
    setSegmentTotal(0)
  }, [])

  const playAudioSegments = useCallback(
    async (
      segments: string[],
      mimeType: string,
      kind: 'confirmation' | 'digest' | 'briefing',
    ) => {
      stopAudio()
      if (segments.length === 0) return

      const runId = playbackRunIdRef.current
      setAutoplayBlocked(false)
      setActiveAudioKind(kind)
      setSegmentTotal(segments.length)

      const playAt = async (index: number) => {
        if (playbackRunIdRef.current !== runId) return
        if (index >= segments.length) {
          stopAudio()
          return
        }

        if (audioUrlRef.current) {
          URL.revokeObjectURL(audioUrlRef.current)
          audioUrlRef.current = null
        }

        setSegmentIndex(index)
        try {
          const url = base64ToAudioUrl(segments[index], mimeType)
          audioUrlRef.current = url
          const audio = new Audio(url)
          audioRef.current = audio

          audio.onended = () => {
            void playAt(index + 1)
          }
          audio.onerror = () => {
            stopAudio()
            setErrorMessage('Could not play audio in this browser.')
          }

          await audio.play()
        } catch (err) {
          stopAudio()
          if (err instanceof DOMException && err.name === 'NotAllowedError') {
            setAutoplayBlocked(true)
          } else {
            setErrorMessage('Audio playback was interrupted.')
          }
        }
      }

      await playAt(0)
    },
    [stopAudio],
  )

  const playBase64Audio = useCallback(
    async (
      base64Audio: string,
      mimeType: string,
      kind: 'confirmation' | 'digest' | 'briefing',
    ) => {
      await playAudioSegments([base64Audio], mimeType, kind)
    },
    [playAudioSegments],
  )

  const refreshLedger = useCallback(async (profileId: string) => {
    setIsLoadingLedger(true)
    try {
      const data = await fetchLedger(profileId)
      setLedgerEntries(data.entries)
      setLedgerSummary(data.summary)
    } catch {
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
    } finally {
      setIsLoadingLedger(false)
    }
  }, [])

  const refreshFamilyData = useCallback(async (profileId: string) => {
    setIsLoadingGrocery(true)
    try {
      const [loadedMembers, loadedGroceries] = await Promise.all([
        fetchFamilyMembers(profileId),
        fetchGroceryItems(profileId),
      ])
      setFamilyMembers(loadedMembers)
      setGroceryItems(loadedGroceries)
      const storedMember = readStoredFamilyMemberId()
      if (storedMember !== null && loadedMembers.some((m) => m.id === storedMember)) {
        setCurrentMemberId(storedMember)
      } else if (storedMember !== null) {
        writeStoredFamilyMemberId(null)
        setCurrentMemberId(null)
      }
    } catch {
      setFamilyMembers([])
      setGroceryItems([])
    } finally {
      setIsLoadingGrocery(false)
    }
  }, [])

  // Boot: resolve locked active profile against live /api/profiles without silent fallback
  useEffect(() => {
    let cancelled = false

    async function boot() {
      try {
        const [loaded, health] = await Promise.all([
          fetchProfiles(),
          fetchHealth().catch(() => null),
        ])
        if (cancelled) return
        setProfiles(loaded)
        setDemoMode(Boolean(health?.demo_mode))

        const storedId = readStoredActiveProfileId()
        if (storedId && loaded.some((p) => p.id === storedId)) {
          setActiveProfileId(storedId)
          setIsLoadingTasks(true)
        } else {
          if (storedId) {
            writeStoredActiveProfileId(null)
          }
          setActiveProfileId(null)
        }
        setBootError(null)
        setBootState('ready')
      } catch (err) {
        if (cancelled) return
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not reach the Rambl server. If waking from sleep, wait a moment and retry.'
        setBootError(msg)
        setBootState('error')
      }
    }

    void boot()
    return () => {
      cancelled = true
    }
  }, [bootAttempt])

  // Load locked space tasks (and khata for business spaces)
  const activeProfileKind = activeProfile?.kind ?? null
  useEffect(() => {
    if (!activeProfileId || !activeProfileKind) {
      return
    }
    let cancelled = false
    const isBusiness = activeProfileKind === 'business'
    const currentId = activeProfileId

    async function loadSpaceData() {
      setIsLoadingGoals(true)
      try {
        const [loadedTasks, loadedGoals] = await Promise.all([
          fetchTasks(currentId),
          fetchGoals(currentId).catch(() => [] as Goal[]),
        ])
        if (!cancelled) {
          setTasks(loadedTasks)
          setGoals(loadedGoals)
        }
      } catch (err) {
        if (!cancelled) {
          const msg =
            err instanceof ApiRequestError
              ? err.message
              : 'Could not load tasks from the Rambl server.'
          setErrorMessage(msg)
        }
      } finally {
        if (!cancelled) {
          setIsLoadingTasks(false)
          setIsLoadingGoals(false)
        }
      }

      if (isBusiness && !cancelled) {
        await refreshLedger(currentId)
      } else if (!cancelled) {
        setLedgerEntries([])
        setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      }

      if (activeProfileKind === 'family' && !cancelled) {
        await refreshFamilyData(currentId)
      } else if (!cancelled) {
        setFamilyMembers([])
        setGroceryItems([])
        setSelectedMemberFilterId(null)
      }
    }

    void loadSpaceData()
    return () => {
      cancelled = true
      stopAudio()
    }
  }, [activeProfileId, activeProfileKind, spaceReloadToken, refreshLedger, refreshFamilyData, stopAudio])

  const clearKhataUndoToast = useCallback(() => {
    if (khataUndoTimerRef.current !== null) {
      window.clearTimeout(khataUndoTimerRef.current)
      khataUndoTimerRef.current = null
    }
    setKhataUndoToast(null)
  }, [])

  useEffect(() => {
    return () => {
      if (khataUndoTimerRef.current !== null) {
        window.clearTimeout(khataUndoTimerRef.current)
      }
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current)
      }
    }
  }, [])

  const lockToProfile = useCallback(
    (nextProfileId: string, nextMemberId: number | null = null) => {
      stopAudio()
      setErrorMessage(null)
      setDigestBanner(null)
      setBriefingData(null)
      setBriefingError(null)
      setLastCapture(null)
      setTasks([])
      setGoals([])
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      setFamilyMembers([])
      setGroceryItems([])
      setSelectedMemberFilterId(null)
      setPendingFamilyProposal(null)
      setPendingKhataProposal(null)
      clearKhataUndoToast()
      setHighlightedTaskId(null)
      setIsLoadingTasks(true)
      writeStoredActiveProfileId(nextProfileId)
      writeStoredFamilyMemberId(nextMemberId)
      setCurrentMemberId(nextMemberId)
      setActiveProfileId(nextProfileId)
      setShowAdmin(false)
      setWorkspaceView('home')
      setActiveHomeSection('home')
      setSettingsFocusSection(null)
      writeWorkspaceViewHash('home')
    },
    [stopAudio, clearKhataUndoToast],
  )

  const handleConfirmExitWorkspace = useCallback(() => {
    stopAudio()
    clearKhataUndoToast()
    writeStoredActiveProfileId(null)
    writeStoredFamilyMemberId(null)
    setShowExitDialog(false)
    setCurrentMemberId(null)
    setActiveProfileId(null)
    setTasks([])
    setGoals([])
    setLedgerEntries([])
    setLedgerSummary(EMPTY_LEDGER_SUMMARY)
    setFamilyMembers([])
    setGroceryItems([])
    setSelectedMemberFilterId(null)
    setDigestBanner(null)
    setBriefingData(null)
    setBriefingError(null)
    setLastCapture(null)
    setPendingFamilyProposal(null)
    setPendingKhataProposal(null)
    setErrorMessage(null)
    setShowAdmin(false)
    setWorkspaceView('home')
    setActiveHomeSection('home')
    setSettingsFocusSection(null)
    setShowOnboarding(false)
    setMarketingPage('home')
    writeMarketingPageHash('home')
  }, [stopAudio, clearKhataUndoToast])

  const handleProfileUpdated = useCallback((updated: Profile) => {
    setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)))
    setBriefingData(null)
    setDigestBanner(null)
  }, [])

  const openWorkspaceView = useCallback(
    (nextView: WorkspaceView, focusSection: 'language' | null = null) => {
      if (nextView === 'admin') {
        stopAudio()
      }
      setShowAdmin(nextView === 'admin')
      setWorkspaceView(nextView)
      setSettingsFocusSection(nextView === 'settings' ? focusSection : null)
      writeWorkspaceViewHash(nextView)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    },
    [stopAudio],
  )

  const navigateHomeSection = useCallback((section: HomeSectionKey) => {
    setShowAdmin(false)
    setWorkspaceView('home')
    setActiveHomeSection(section)
    setSettingsFocusSection(null)
    writeWorkspaceViewHash('home')

    const scrollNow = () => {
      if (section === 'home') {
        window.scrollTo({ top: 0, behavior: 'smooth' })
        return
      }
      const targetId =
        section === 'board'
          ? 'board-section'
          : section === 'goals'
            ? 'goals-section'
            : isBusinessSpace
              ? 'khata-section'
              : 'grocery-section'
      document.getElementById(targetId)?.scrollIntoView({ behavior: 'smooth', block: 'start' })
    }
    window.setTimeout(scrollNow, 50)
  }, [isBusinessSpace])

  const handleQuickNewRambl = useCallback(() => {
    setShowAdmin(false)
    setWorkspaceView('home')
    setActiveHomeSection('home')
    writeWorkspaceViewHash('home')
    window.setTimeout(() => {
      document.getElementById('capture-dock')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      const input = document.getElementById('rambl-text-input')
      if (input instanceof HTMLInputElement || input instanceof HTMLTextAreaElement) {
        input.focus()
      }
    }, 60)
  }, [])

  const handleQuickAddBill = useCallback(() => {
    setShowAdmin(false)
    setWorkspaceView('home')
    setActiveHomeSection('home')
    writeWorkspaceViewHash('home')
    window.setTimeout(() => {
      document.getElementById('capture-dock')?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      const fileInput = document.getElementById('bill-upload-input')
      if (fileInput instanceof HTMLInputElement) {
        fileInput.click()
      }
    }, 70)
  }, [])

  const handleJoinedFamily = useCallback(
    (result: FamilyInviteJoinResponse) => {
      setProfiles((prev) => {
        const filtered = prev.filter((p) => p.id !== result.profile.id)
        return [...filtered, result.profile]
      })
      window.history.replaceState({}, '', '/')
      setJoinToken(null)
      setBootState('ready')
      lockToProfile(result.profile.id, result.member.id)
      setFamilyMembers(result.members)
      const roleLabel = FAMILY_ROLE_LABELS[result.member.role]
      const joinedAs =
        result.member.role === 'dad' ||
        result.member.role === 'mom' ||
        result.member.role === 'son' ||
        result.member.role === 'daughter'
          ? result.member.name.toLowerCase() === roleLabel.toLowerCase()
            ? roleLabel
            : `${roleLabel} (${result.member.name})`
          : result.member.name
      setJoinWelcomeToast(`Joined as ${joinedAs}. Tasks for you will appear here.`)
    },
    [lockToProfile],
  )

  const handleExitJoin = useCallback(() => {
    window.history.replaceState({}, '', '/')
    setJoinToken(null)
  }, [])

  const handleFamilyMembersChanged = useCallback(
    (profileId: string, nextMembers: FamilyMember[]) => {
      if (profileId !== activeProfileId) return
      setFamilyMembers(nextMembers)
      if (currentMemberId !== null && !nextMembers.some((m) => m.id === currentMemberId)) {
        writeStoredFamilyMemberId(null)
        setCurrentMemberId(null)
      }
      if (
        selectedMemberFilterId !== null &&
        !nextMembers.some((m) => m.id === selectedMemberFilterId)
      ) {
        setSelectedMemberFilterId(null)
      }
    },
    [activeProfileId, currentMemberId, selectedMemberFilterId],
  )

  const handleSelectDeviceMember = useCallback(
    (profileId: string, member: FamilyMember) => {
      if (profileId !== activeProfileId) {
        lockToProfile(profileId, member.id)
        return
      }
      writeStoredFamilyMemberId(member.id)
      setCurrentMemberId(member.id)
      setShowAdmin(false)
      setWorkspaceView('home')
      writeWorkspaceViewHash('home')
    },
    [activeProfileId, lockToProfile],
  )

  const handleOnboardingComplete = useCallback(
    (createdProfile: Profile) => {
      setProfiles((prev) => {
        const filtered = prev.filter((p) => p.id !== createdProfile.id)
        return [...filtered, createdProfile]
      })
      lockToProfile(createdProfile.id)
    },
    [lockToProfile],
  )

  const handleActiveProfileDeleted = useCallback(
    (remainingProfiles: Profile[]) => {
      stopAudio()
      writeStoredActiveProfileId(null)
      writeStoredFamilyMemberId(null)
      setCurrentMemberId(null)
      setProfiles(remainingProfiles)
      setActiveProfileId(null)
      setTasks([])
      setGoals([])
      setLedgerEntries([])
      setLedgerSummary(EMPTY_LEDGER_SUMMARY)
      setFamilyMembers([])
      setGroceryItems([])
      setSelectedMemberFilterId(null)
      setDigestBanner(null)
      setBriefingData(null)
      setBriefingError(null)
      setLastCapture(null)
      setPendingFamilyProposal(null)
      setPendingKhataProposal(null)
      clearKhataUndoToast()
      setErrorMessage(null)
      setShowAdmin(false)
      setWorkspaceView('home')
      writeMarketingPageHash('home')
    },
    [stopAudio, clearKhataUndoToast],
  )

  const handleDemoResetComplete = useCallback(
    (seededProfiles: Profile[]) => {
      stopAudio()
      setProfiles(seededProfiles)
      setPendingFamilyProposal(null)
      setPendingKhataProposal(null)
      clearKhataUndoToast()
      setDigestBanner(null)
      setBriefingData(null)
      setBriefingError(null)
      setLastCapture(null)
      setSelectedMemberFilterId(null)
      setHighlightedTaskId(null)
      writeStoredFamilyMemberId(null)
      setCurrentMemberId(null)

      if (activeProfileId && seededProfiles.some((p) => p.id === activeProfileId)) {
        setIsLoadingTasks(true)
        setSpaceReloadToken((n) => n + 1)
      } else {
        writeStoredActiveProfileId(null)
        setActiveProfileId(null)
        setTasks([])
        setGoals([])
        setLedgerEntries([])
        setLedgerSummary(EMPTY_LEDGER_SUMMARY)
        setFamilyMembers([])
        setGroceryItems([])
      }
    },
    [activeProfileId, stopAudio, clearKhataUndoToast],
  )

  const handleCaptureResponse = useCallback(
    async (result: VoiceTasksResponse, source: 'voice' | 'text') => {
      if (!activeProfileId) return

      // If family extraction returned an assignment confirm proposal, display it without saving yet
      if (result.pending_proposal) {
        setPendingFamilyProposal(result.pending_proposal)
        return
      }

      setPendingFamilyProposal(null)
      if (result.tasks.length > 0) {
        setTasks((prev) => {
          const existingIds = new Set(result.tasks.map((t) => t.id))
          const filtered = prev.filter((t) => !existingIds.has(t.id))
          return [...result.tasks, ...filtered]
        })
      }

      if (result.goals && result.goals.length > 0) {
        setGoals((prev) => {
          const incoming = result.goals ?? []
          const existingIds = new Set(incoming.map((g) => g.id))
          const filtered = prev.filter((g) => !existingIds.has(g.id))
          return [...incoming, ...filtered]
        })
      }

      // If business khata confirm proposal returned, tasks above already saved; khata waits on card
      if (result.pending_khata_proposal) {
        setPendingKhataProposal(result.pending_khata_proposal)
        return
      }

      setPendingKhataProposal(null)

      if (result.ledger_entries && result.ledger_entries.length > 0) {
        await refreshLedger(activeProfileId)
      }

      if (result.grocery_items && result.grocery_items.length > 0) {
        try {
          const latestGroceries = await fetchGroceryItems(activeProfileId)
          setGroceryItems(latestGroceries)
        } catch {
          // Keep existing items if refresh fails.
        }
      }

      setLastCapture({
        transcript: result.transcript,
        languageCode: result.language_code,
        confirmationText: result.confirmation_text,
        audioBase64: result.confirmation_audio_base64,
        audioMimeType: result.audio_mime_type,
        fallbackUsed: result.fallback_used,
        ttsWarning: result.tts_warning,
        intentLabel: result.intent_label ?? null,
        unmatchedAssignees: result.unmatched_assignees ?? [],
        source,
      })

      if (result.confirmation_audio_base64) {
        await playBase64Audio(
          result.confirmation_audio_base64,
          result.audio_mime_type,
          'confirmation',
        )
      }
    },
    [activeProfileId, playBase64Audio, refreshLedger],
  )

  const handleConfirmKhataProposal = useCallback(
    async (
      proposalId: string,
      overrides: Array<{ index: number; amount_inr: number }>,
    ) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      setIsConfirmingKhataProposal(true)
      try {
        const saved = await confirmKhataCapture(proposalId, overrides)
        await handleCaptureResponse(saved, 'text')
        if (saved.ledger_entries && saved.ledger_entries.length > 0) {
          clearKhataUndoToast()
          const entryIds = saved.ledger_entries.map((e) => e.id)
          setKhataUndoToast({
            profileId: activeProfileId,
            entryIds,
            message: formatSavedKhataSummary(saved.ledger_entries),
          })
          khataUndoTimerRef.current = window.setTimeout(() => {
            khataUndoTimerRef.current = null
            setKhataUndoToast(null)
          }, 10_000)
        }
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not save those khata entries right now. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsConfirmingKhataProposal(false)
      }
    },
    [activeProfileId, handleCaptureResponse, clearKhataUndoToast],
  )

  const handleCancelKhataProposal = useCallback(async (proposalId: string) => {
    setPendingKhataProposal(null)
    try {
      await cancelKhataCapture(proposalId)
    } catch {
      // Non-blocking.
    }
  }, [])

  const handleUndoKhata = useCallback(async () => {
    if (!khataUndoToast || isUndoingKhata) return
    const target = khataUndoToast
    setErrorMessage(null)
    setIsUndoingKhata(true)
    try {
      await undoKhataEntries(target.profileId, target.entryIds)
      clearKhataUndoToast()
      if (activeProfileId === target.profileId) {
        await refreshLedger(target.profileId)
      }
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not undo those khata entries right now.'
      setErrorMessage(msg)
    } finally {
      setIsUndoingKhata(false)
    }
  }, [khataUndoToast, isUndoingKhata, activeProfileId, clearKhataUndoToast, refreshLedger])

  const handleConfirmFamilyProposal = useCallback(
    async (
      proposalId: string,
      overrides: Array<{ index: number; assignee_member_id: number | null }>,
    ) => {
      setErrorMessage(null)
      setIsConfirmingFamilyProposal(true)
      try {
        const saved = await confirmFamilyCapture(proposalId, overrides)
        await handleCaptureResponse(saved, 'text')
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not confirm that task right now. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsConfirmingFamilyProposal(false)
      }
    },
    [handleCaptureResponse],
  )

  const handleCancelFamilyProposal = useCallback(async (proposalId: string) => {
    setPendingFamilyProposal(null)
    try {
      await cancelFamilyCapture(proposalId)
    } catch {
      // Non-blocking.
    }
  }, [])

  const handleClipReady = useCallback(
    async (clip: RecordedClip) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      setIsProcessing(true)
      try {
        const result = await uploadVoiceTasks(
          clip.blob,
          clip.filename,
          clip.mimeType,
          activeProfileId,
          isFamilySpace ? activeMemberId : null,
          isFamilySpace,
          isBusinessSpace,
        )
        await handleCaptureResponse(result, 'voice')
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not upload your recording. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsProcessing(false)
      }
    },
    [activeProfileId, isFamilySpace, isBusinessSpace, activeMemberId, handleCaptureResponse],
  )

  const {
    isRecording,
    isSupported,
    elapsedMs,
    recorderError,
    startRecording,
    stopRecording,
    clearRecorderError,
  } = useAudioRecorder((clip) => {
    void handleClipReady(clip)
  })

  const handleDocumentSaved = useCallback(
    async (result: DocumentConfirmResponse) => {
      if (!activeProfileId) return
      if (result.tasks.length > 0) {
        setTasks((prev) => {
          const existingIds = new Set(result.tasks.map((t) => t.id))
          const filtered = prev.filter((t) => !existingIds.has(t.id))
          return [...result.tasks, ...filtered]
        })
      }
      if (result.ledger_entries.length > 0) {
        await refreshLedger(activeProfileId)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleSubmitText = useCallback(
    async (text: string) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      clearRecorderError()
      setIsProcessing(true)
      try {
        const result = await submitTextTasks(
          text,
          activeProfileId,
          isFamilySpace ? activeMemberId : null,
          isFamilySpace,
          isBusinessSpace,
        )
        await handleCaptureResponse(result, 'text')
      } catch (err) {
        const msg =
          err instanceof ApiRequestError
            ? err.message
            : 'Could not extract tasks right now. Please try again.'
        setErrorMessage(msg)
      } finally {
        setIsProcessing(false)
      }
    },
    [
      activeProfileId,
      isFamilySpace,
      isBusinessSpace,
      activeMemberId,
      clearRecorderError,
      handleCaptureResponse,
    ],
  )

  const handleMarkCantDo = useCallback(
    async (task: Task) => {
      if (!activeProfileId || activeMemberId === null) return
      setErrorMessage(null)
      setPendingTaskIds((prev) => new Set(prev).add(task.id))
      try {
        const updated = await markTaskCantDo(task.id, activeProfileId, activeMemberId)
        setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not update that task.'
        setErrorMessage(msg)
      } finally {
        setPendingTaskIds((prev) => {
          const next = new Set(prev)
          next.delete(task.id)
          return next
        })
      }
    },
    [activeProfileId, activeMemberId],
  )

  const handleClaimTask = useCallback(
    async (task: Task) => {
      if (!activeProfileId || activeMemberId === null) return
      setErrorMessage(null)
      setPendingTaskIds((prev) => new Set(prev).add(task.id))
      try {
        const updated = await claimUnassignedTask(task.id, activeProfileId, activeMemberId)
        setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not claim that task.'
        setErrorMessage(msg)
      } finally {
        setPendingTaskIds((prev) => {
          const next = new Set(prev)
          next.delete(task.id)
          return next
        })
      }
    },
    [activeProfileId, activeMemberId],
  )

  const handleFocusNotificationTask = useCallback(
    async (notif: MemberNotification) => {
      void handleMarkNotificationRead(notif.id)
      if (!notif.task_id || !activeProfileId) return
      const targetId = notif.task_id
      setShowAdmin(false)
      setWorkspaceView('home')
      setActiveHomeSection('board')
      writeWorkspaceViewHash('home')
      setSelectedMemberFilterId(null)
      await syncFamilySpace()
      setHighlightedTaskId(targetId)
      if (highlightTimerRef.current !== null) {
        window.clearTimeout(highlightTimerRef.current)
      }
      window.setTimeout(() => {
        const el = document.getElementById(`task-card-${targetId}`)
        el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }, 80)
      highlightTimerRef.current = window.setTimeout(() => {
        setHighlightedTaskId(null)
      }, 2800)
    },
    [activeProfileId, handleMarkNotificationRead, syncFamilySpace],
  )

  const handleInspectTask = useCallback((taskId: number) => {
    setShowAdmin(false)
    setWorkspaceView('home')
    setActiveHomeSection('board')
    writeWorkspaceViewHash('home')
    setSelectedMemberFilterId(null)
    setHighlightedTaskId(taskId)
    if (highlightTimerRef.current !== null) {
      window.clearTimeout(highlightTimerRef.current)
    }
    window.setTimeout(() => {
      const el = document.getElementById(`task-card-${taskId}`)
      el?.scrollIntoView({ behavior: 'smooth', block: 'center' })
    }, 80)
    highlightTimerRef.current = window.setTimeout(() => {
      setHighlightedTaskId(null)
    }, 2800)
  }, [])

  const handleMarkAllNotificationsRead = useCallback(async () => {
    await Promise.all(unreadNotifications.map((n) => handleMarkNotificationRead(n.id)))
  }, [unreadNotifications, handleMarkNotificationRead])

  const handleToggleDone = useCallback(
    async (task: Task) => {
      setErrorMessage(null)
      setPendingTaskIds((prev) => new Set(prev).add(task.id))
      try {
        const updated = await toggleTaskDone(
          task.id,
          !task.done,
          isFamilySpace ? activeMemberId : null,
        )
        if (updated.next_occurrence_id && activeProfileId) {
          const reloaded = await fetchTasks(activeProfileId)
          setTasks(reloaded)
        } else {
          setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
        }
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not update that task.'
        setErrorMessage(msg)
      } finally {
        setPendingTaskIds((prev) => {
          const next = new Set(prev)
          next.delete(task.id)
          return next
        })
      }
    },
    [activeProfileId, isFamilySpace, activeMemberId],
  )

  const handleAddGrocery = useCallback(
    async (name: string, quantityText: string | null) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await createGroceryItem({
          profile_id: activeProfileId,
          name,
          quantity_text: quantityText,
          added_by_member_id: activeMemberId,
        })
        const latest = await fetchGroceryItems(activeProfileId)
        setGroceryItems(latest)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not add grocery item.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId, activeMemberId],
  )

  const handleToggleGroceryDone = useCallback(
    async (item: GroceryItem) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        const updated = await toggleGroceryDone(activeProfileId, item.id, !item.done)
        setGroceryItems((prev) => prev.map((g) => (g.id === updated.id ? updated : g)))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not update grocery item.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId],
  )

  const handleDeleteGrocery = useCallback(
    async (itemId: number) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await deleteGroceryItem(activeProfileId, itemId)
        setGroceryItems((prev) => prev.filter((g) => g.id !== itemId))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not delete grocery item.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId],
  )

  const handleClearDoneGroceries = useCallback(async () => {
    if (!activeProfileId) return
    setErrorMessage(null)
    try {
      await clearDoneGroceries(activeProfileId)
      setGroceryItems((prev) => prev.filter((g) => !g.done))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not clear completed groceries.'
      setErrorMessage(msg)
    }
  }, [activeProfileId])

  const handleUpdateReminder = useCallback(
    async (taskId: number, reminderAt: string | null) => {
      setErrorMessage(null)
      setPendingTaskIds((prev) => new Set(prev).add(taskId))
      try {
        const updated = await updateTaskReminder(taskId, reminderAt)
        setTasks((prev) => prev.map((t) => (t.id === updated.id ? updated : t)))
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not update that reminder.'
        setErrorMessage(msg)
      } finally {
        setPendingTaskIds((prev) => {
          const next = new Set(prev)
          next.delete(taskId)
          return next
        })
      }
    },
    [],
  )

  const handleDeleteTask = useCallback(async (taskId: number) => {
    setErrorMessage(null)
    setPendingTaskIds((prev) => new Set(prev).add(taskId))
    try {
      await deleteTask(taskId)
      setTasks((prev) => prev.filter((t) => t.id !== taskId))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not delete that task.'
      setErrorMessage(msg)
    } finally {
      setPendingTaskIds((prev) => {
        const next = new Set(prev)
        next.delete(taskId)
        return next
      })
    }
  }, [])

  const handleUpdateGoalStatus = useCallback(async (goalId: number, status: GoalStatus) => {
    setErrorMessage(null)
    setPendingGoalIds((prev) => new Set(prev).add(goalId))
    try {
      const updated = await updateGoalStatus(goalId, status)
      setGoals((prev) => prev.map((g) => (g.id === updated.id ? updated : g)))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not update that goal.'
      setErrorMessage(msg)
    } finally {
      setPendingGoalIds((prev) => {
        const next = new Set(prev)
        next.delete(goalId)
        return next
      })
    }
  }, [])

  const handleDeleteGoal = useCallback(async (goalId: number) => {
    setErrorMessage(null)
    setPendingGoalIds((prev) => new Set(prev).add(goalId))
    try {
      await deleteGoal(goalId)
      setGoals((prev) => prev.filter((g) => g.id !== goalId))
    } catch (err) {
      const msg =
        err instanceof ApiRequestError ? err.message : 'Could not delete that goal.'
      setErrorMessage(msg)
    } finally {
      setPendingGoalIds((prev) => {
        const next = new Set(prev)
        next.delete(goalId)
        return next
      })
    }
  }, [])

  const handleAddLedgerEntry = useCallback(
    async (payload: {
      kind: LedgerKind
      amount_inr: number
      party_name?: string | null
      note?: string
    }) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await createLedgerEntry({ ...payload, profile_id: activeProfileId })
        await refreshLedger(activeProfileId)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not save khata entry.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleDeleteLedgerEntry = useCallback(
    async (entryId: number) => {
      if (!activeProfileId) return
      setErrorMessage(null)
      try {
        await deleteLedgerEntry(entryId)
        await refreshLedger(activeProfileId)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not delete khata entry.'
        setErrorMessage(msg)
      }
    },
    [activeProfileId, refreshLedger],
  )

  const handleDraftDuesReminder = useCallback(
    async (partyName: string): Promise<DuesReminderDraftResponse | null> => {
      if (!activeProfileId) return null
      setErrorMessage(null)
      try {
        return await draftDuesReminder(activeProfileId, partyName)
      } catch (err) {
        const msg =
          err instanceof ApiRequestError ? err.message : 'Could not draft reminder.'
        setErrorMessage(msg)
        return null
      }
    },
    [activeProfileId],
  )

  const handleSpeakDigest = useCallback(async () => {
    if (!activeProfileId) return
    if (activeAudioKind === 'digest') {
      stopAudio()
      return
    }
    setErrorMessage(null)
    setIsDigestLoading(true)
    try {
      const digest = await fetchDigest(activeProfileId)
      setDigestBanner({
        text: digest.digest_text,
        audioBase64: digest.audio_base64,
        audioMimeType: digest.audio_mime_type,
        cached: digest.cached,
      })
      if (digest.audio_base64) {
        await playBase64Audio(digest.audio_base64, digest.audio_mime_type, 'digest')
      }
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not generate your spoken digest right now.'
      setErrorMessage(msg)
    } finally {
      setIsDigestLoading(false)
    }
  }, [activeAudioKind, activeProfileId, playBase64Audio, stopAudio])

  const handleMorningBriefing = useCallback(async () => {
    if (!activeProfileId) return
    setErrorMessage(null)
    setBriefingError(null)
    setIsBriefingLoading(true)
    try {
      const result = await fetchBriefing(activeProfileId)
      setBriefingData(result)
      const segments =
        result.audio_segments && result.audio_segments.length > 0
          ? result.audio_segments
          : result.audio_base64
            ? [result.audio_base64]
            : []
      if (segments.length > 0) {
        await playAudioSegments(segments, result.audio_mime_type, 'briefing')
      }
    } catch (err) {
      const msg =
        err instanceof ApiRequestError
          ? err.message
          : 'Could not prepare your morning briefing right now.'
      setBriefingError(msg)
    } finally {
      setIsBriefingLoading(false)
    }
  }, [activeProfileId, playAudioSegments])

  // Invite join flow (/join/<token>) takes precedence before normal boot
  if (joinToken) {
    return (
      <MotionConfig reducedMotion="user">
        <Suspense
          fallback={
            <div className="boot-shell">
              <div className="boot-card">
                <Loader2 className="icon-spin" size={20} strokeWidth={2} />
                <p className="boot-caption">Loading invite...</p>
              </div>
            </div>
          }
        >
          <FamilyJoinPage
            token={joinToken}
            onJoined={handleJoinedFamily}
            onCancelToHome={handleExitJoin}
          />
        </Suspense>
      </MotionConfig>
    )
  }

  // Boot loading / offline states
  if (bootState === 'loading') {
    return (
      <MotionConfig reducedMotion="user">
        <div className="boot-shell">
          <div className="boot-card">
            <div className="brand-row">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <h1 className="brand-name">Rambl</h1>
            </div>
            <p className="boot-caption">Loading your workspace...</p>
          </div>
        </div>
      </MotionConfig>
    )
  }

  if (bootState === 'error') {
    return (
      <MotionConfig reducedMotion="user">
        <div className="boot-shell">
          <div className="boot-card">
            <div className="brand-row">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <h1 className="brand-name">Rambl</h1>
            </div>
            <p className="boot-error-text" role="alert">
              {bootError}
            </p>
            <button
              type="button"
              className="briefing-button"
              onClick={() => {
                setBootState('loading')
                setBootAttempt((n) => n + 1)
              }}
            >
              <RefreshCw size={14} strokeWidth={2} />
              <span>Retry connection</span>
            </button>
          </div>
        </div>
      </MotionConfig>
    )
  }

  // New visitor (no active locked space) sees Landing / Marketing pages -> Onboarding on Get started / Try voice
  if (!activeProfile && !showAdmin) {
    const startOnboarding = (lang?: LanguageMix, stepOverride?: 1 | 2) => {
      if (lang) {
        setOnboardingInitLang(lang)
        setOnboardingInitStep(stepOverride ?? 2)
      } else {
        setOnboardingInitLang('te-en')
        setOnboardingInitStep(stepOverride ?? 1)
      }
      setShowOnboarding(true)
      window.scrollTo({ top: 0, behavior: 'smooth' })
    }

    return (
      <MotionConfig reducedMotion="user">
        <Suspense
          fallback={
            <div className="boot-shell">
              <div className="boot-card">
                <Loader2 className="icon-spin" size={20} strokeWidth={2} />
                <p className="boot-caption">Loading Rambl...</p>
              </div>
            </div>
          }
        >
          {showOnboarding ? (
            <OnboardingFlow
              key={`${onboardingInitLang}-${onboardingInitStep}`}
              existingCount={profiles.length}
              initialLanguage={onboardingInitLang}
              initialStep={onboardingInitStep}
              isPlayingAudio={activeAudioKind === 'confirmation'}
              onPlayConfirmationAudio={(b64, mime) => {
                void playBase64Audio(b64, mime, 'confirmation')
              }}
              onStopAudio={stopAudio}
              onComplete={(created) => {
                setShowOnboarding(false)
                setMarketingPage('home')
                writeMarketingPageHash('home')
                handleOnboardingComplete(created)
              }}
              onOpenAdmin={() => setShowAdmin(true)}
              onBackToLanding={() => {
                stopAudio()
                setShowOnboarding(false)
              }}
            />
          ) : marketingPage === 'how-it-works' ? (
            <HowItWorksPage
              existingCount={profiles.length}
              onNavigate={navigateMarketingPage}
              onGetStarted={() => startOnboarding()}
              onOpenAdmin={() => setShowAdmin(true)}
            />
          ) : marketingPage === 'languages' ? (
            <LanguagesPage
              existingCount={profiles.length}
              onNavigate={navigateMarketingPage}
              onSelectLanguage={(lang) => startOnboarding(lang, 2)}
              onGetStarted={() => startOnboarding()}
              onOpenAdmin={() => setShowAdmin(true)}
            />
          ) : marketingPage === 'privacy' ? (
            <PrivacyPage
              existingCount={profiles.length}
              onNavigate={navigateMarketingPage}
              onGetStarted={() => startOnboarding()}
              onOpenAdmin={() => setShowAdmin(true)}
            />
          ) : marketingPage === 'demo' ? (
            <DemoPage
              existingCount={profiles.length}
              onNavigate={navigateMarketingPage}
              onGetStarted={() => startOnboarding()}
              onOpenAdmin={() => setShowAdmin(true)}
            />
          ) : (
            <LandingPage
              existingCount={profiles.length}
              onNavigate={navigateMarketingPage}
              onGetStarted={(lang) => startOnboarding(lang)}
              onTryVoice={() => startOnboarding('te-en', 2)}
              onOpenAdmin={() => setShowAdmin(true)}
            />
          )}
        </Suspense>
      </MotionConfig>
    )
  }

  const openCount = tasks.filter((t) => !t.done).length
  const overdueCount = tasks.filter((t) => !t.done && t.overdue).length
  const updatesBadgeCount = isFamilySpace ? unreadNotifications.length : overdueCount
  const visibleError = errorMessage ?? recorderError
  const languageLabel = activeProfile
    ? `${formatLanguageLabel(activeProfile.language_mix)}${activeProfile.script === 'roman' ? ' · Roman' : ''}`
    : ''

  // Admin opened before any space is locked on this device (from Landing / Onboarding)
  if (!activeProfile) {
    return (
      <MotionConfig reducedMotion="user">
        <div className="page-shell">
          <header className="top-bar">
            <div className="identity-strip">
              <div className="brand-row">
                <span className="brand-mark" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                  <span />
                </span>
                <h1 className="brand-name">Rambl</h1>
              </div>
              <p className="brand-tagline">Just rambl. We&apos;ll sort it.</p>
            </div>
          </header>

          <main className="main-content">
            <Suspense
              fallback={
                <div className="admin-card">
                  <p className="boot-caption">Loading Admin...</p>
                </div>
              }
            >
              <AdminPanel
                profiles={profiles}
                activeProfileId={activeProfileId}
                currentMemberId={currentMember?.id ?? null}
                demoMode={demoMode}
                onProfilesChanged={(nextList) => setProfiles(nextList)}
                onDemoResetComplete={handleDemoResetComplete}
                onMakeActive={(id) => lockToProfile(id, null)}
                onActiveProfileDeleted={handleActiveProfileDeleted}
                onFamilyMembersChanged={handleFamilyMembersChanged}
                onSelectDeviceMember={handleSelectDeviceMember}
                onPlayConfirmationAudio={(b64, mime) => {
                  void playBase64Audio(b64, mime, 'confirmation')
                }}
                onClose={() => setShowAdmin(false)}
              />
            </Suspense>
          </main>
        </div>
      </MotionConfig>
    )
  }

  const effectiveView: WorkspaceView = showAdmin ? 'admin' : workspaceView
  const greetingName =
    currentMember?.name || activeProfile.owner_name.trim() || activeProfile.name

  const triggerVoiceCapture = () => {
    if (effectiveView !== 'home') {
      setShowAdmin(false)
      setWorkspaceView('home')
      setActiveHomeSection('home')
      writeWorkspaceViewHash('home')
      window.setTimeout(() => {
        document
          .getElementById('capture-dock')
          ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      }, 80)
      stopAudio()
      setErrorMessage(null)
      void startRecording()
      return
    }
    if (isRecording) {
      stopRecording()
    } else {
      document
        .getElementById('capture-dock')
        ?.scrollIntoView({ behavior: 'smooth', block: 'center' })
      stopAudio()
      setErrorMessage(null)
      void startRecording()
    }
  }

  return (
    <MotionConfig reducedMotion="user">
      <div className="workspace-shell">
        <WorkspaceSidebar
          profile={activeProfile}
          currentMember={currentMember}
          activeView={effectiveView}
          activeHomeSection={activeHomeSection}
          updatesBadgeCount={updatesBadgeCount}
          isRecording={isRecording}
          isProcessing={isProcessing}
          isVoiceSupported={isSupported}
          onSelectHomeSection={navigateHomeSection}
          onSelectView={(view) => openWorkspaceView(view)}
          onOpenLanguageSettings={() => openWorkspaceView('settings', 'language')}
          onQuickNewRambl={handleQuickNewRambl}
          onQuickVoiceAssistant={triggerVoiceCapture}
          onQuickAddBill={handleQuickAddBill}
          onRequestExit={() => setShowExitDialog(true)}
        />

        <div className="workspace-content-col">
          {/* Compact mobile/tablet top bar (hidden on desktop >= 1024px where sidebar is shown) */}
          <header className="workspace-mobile-topbar">
            <div className="mobile-brand-group">
              <span className="brand-mark" aria-hidden="true">
                <span />
                <span />
                <span />
                <span />
              </span>
              <div className="mobile-brand-text">
                <span className="brand-name">Rambl</span>
                <span className="mobile-space-caption">
                  {activeProfile.name} · {KIND_LABELS[activeProfile.kind]}
                </span>
              </div>
            </div>

            <div className="mobile-topbar-actions">
              <button
                type="button"
                className={`subtle-action-button mobile-icon-btn ${
                  effectiveView === 'updates' ? 'is-active-link' : ''
                }`}
                onClick={() => openWorkspaceView('updates')}
                aria-label={`Updates${updatesBadgeCount > 0 ? ` (${updatesBadgeCount})` : ''}`}
              >
                <Bell size={15} strokeWidth={2} />
                {updatesBadgeCount > 0 && (
                  <span className="mobile-badge-dot">{updatesBadgeCount}</span>
                )}
              </button>

              <button
                type="button"
                className="subtle-action-button mobile-icon-btn"
                onClick={() => setShowExitDialog(true)}
                disabled={isRecording}
                aria-label="Exit workspace"
                title="Exit workspace"
              >
                <LogOut size={15} strokeWidth={2} />
              </button>
            </div>
          </header>

          <main className="workspace-main">
            {effectiveView === 'admin' ? (
              <Suspense
                fallback={
                  <div className="admin-card">
                    <p className="boot-caption">Loading Admin...</p>
                  </div>
                }
              >
                <AdminPanel
                  profiles={profiles}
                  activeProfileId={activeProfileId}
                  currentMemberId={currentMember?.id ?? null}
                  demoMode={demoMode}
                  onProfilesChanged={(nextList) => setProfiles(nextList)}
                  onDemoResetComplete={handleDemoResetComplete}
                  onMakeActive={(id) => lockToProfile(id, null)}
                  onActiveProfileDeleted={handleActiveProfileDeleted}
                  onFamilyMembersChanged={handleFamilyMembersChanged}
                  onSelectDeviceMember={handleSelectDeviceMember}
                  onPlayConfirmationAudio={(b64, mime) => {
                    void playBase64Audio(b64, mime, 'confirmation')
                  }}
                  onRequestExit={() => setShowExitDialog(true)}
                  onClose={() => openWorkspaceView('home')}
                />
              </Suspense>
            ) : effectiveView === 'settings' ? (
              <Suspense
                fallback={
                  <div className="admin-card">
                    <p className="boot-caption">Loading Settings...</p>
                  </div>
                }
              >
                <SettingsPage
                  key={`${activeProfile.id}-${activeProfile.language_mix}-${activeProfile.script}-${activeProfile.owner_name}-${activeProfile.name}-${activeProfile.business_type}-${activeProfile.briefing_time ?? ''}`}
                  profile={activeProfile}
                  currentMember={currentMember}
                  focusSection={settingsFocusSection}
                  notificationPermission={notificationPermission}
                  isFamilySpace={isFamilySpace}
                  speakAlerts={speakAlerts}
                  isRecording={isRecording}
                  onEnableReminders={enableReminders}
                  onToggleSpeakAlerts={toggleSpeakAlerts}
                  onProfileUpdated={handleProfileUpdated}
                  onBackHome={() => openWorkspaceView('home')}
                  onOpenAdmin={() => openWorkspaceView('admin')}
                  onOpenPrivacy={() => openWorkspaceView('privacy')}
                  onRequestExit={() => setShowExitDialog(true)}
                />
              </Suspense>
            ) : effectiveView === 'updates' ? (
              <Suspense
                fallback={
                  <div className="admin-card">
                    <p className="boot-caption">Loading Updates...</p>
                  </div>
                }
              >
                <UpdatesPage
                  profile={activeProfile}
                  isFamilySpace={isFamilySpace}
                  hasClaimedMember={Boolean(currentMember)}
                  notifications={familyNotifications}
                  unreadNotifications={unreadNotifications}
                  tasks={tasks}
                  goals={goals}
                  onMarkRead={handleMarkNotificationRead}
                  onMarkAllRead={handleMarkAllNotificationsRead}
                  onInspectNotification={handleFocusNotificationTask}
                  onInspectTask={handleInspectTask}
                  onInspectGoals={() => navigateHomeSection('goals')}
                  onBackHome={() => openWorkspaceView('home')}
                />
              </Suspense>
            ) : effectiveView === 'privacy' ? (
              <Suspense
                fallback={
                  <div className="admin-card">
                    <p className="boot-caption">Loading Privacy &amp; Safety...</p>
                  </div>
                }
              >
                <PrivacyPage
                  existingCount={profiles.length}
                  onNavigate={navigateMarketingPage}
                  onGetStarted={() => openWorkspaceView('home')}
                  onOpenAdmin={() => openWorkspaceView('admin')}
                  onBackInWorkspace={() => openWorkspaceView('settings')}
                />
              </Suspense>
            ) : (
              <>
                {/* Dashboard Greeting Header (Resolve-style content column title) */}
                <header className="dashboard-greeting-bar">
                  <div className="dashboard-greeting-copy">
                    <h1 className="dashboard-greeting-title">
                      {getTimeGreeting()}, {greetingName}
                    </h1>
                    <div className="dashboard-greeting-meta">
                      <span className="identity-space">
                        {activeProfile.name} · {KIND_LABELS[activeProfile.kind]}
                      </span>
                      {currentMember && (
                        <span className="identity-chip is-member-identity">
                          <UserCheck size={12} strokeWidth={2} />
                          <span>
                            You are {currentMember.name} · {FAMILY_ROLE_LABELS[currentMember.role]}
                          </span>
                        </span>
                      )}
                      <button
                        type="button"
                        className="identity-chip is-clickable"
                        onClick={() => openWorkspaceView('settings', 'language')}
                        title="Change space language"
                      >
                        <Globe size={12} strokeWidth={2} />
                        <span>{languageLabel}</span>
                      </button>
                      {activeProfile.briefing_time && (
                        <span className="identity-meta-item">
                          <Clock size={12} strokeWidth={2} />
                          <span>Briefing {activeProfile.briefing_time} IST</span>
                        </span>
                      )}
                      {!isLoadingTasks && (
                        <span className="identity-meta-item">
                          {openCount === 0
                            ? 'All clear'
                            : `${openCount} ${openCount === 1 ? 'task open' : 'tasks open'}`}
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="header-actions">
                    {notificationPermission === 'default' && (
                      <button
                        type="button"
                        className="subtle-action-button"
                        onClick={() => void enableReminders()}
                      >
                        <Bell size={14} strokeWidth={2} />
                        <span>Enable reminders</span>
                      </button>
                    )}

                    {notificationPermission === 'granted' && (
                      <span
                        className="reminders-on-label"
                        title="Browser reminders active while tab is open"
                      >
                        <BellRing size={13} strokeWidth={2} />
                        <span>Reminders on</span>
                      </span>
                    )}

                    <button
                      type="button"
                      className={`digest-button ${activeAudioKind === 'digest' ? 'is-speaking' : ''}`}
                      onClick={() => void handleSpeakDigest()}
                      disabled={isDigestLoading || isRecording}
                    >
                      {isDigestLoading ? (
                        <>
                          <Loader2 className="icon-spin" size={15} strokeWidth={2} />
                          <span>Preparing...</span>
                        </>
                      ) : activeAudioKind === 'digest' ? (
                        <>
                          <Square size={13} fill="currentColor" strokeWidth={2} />
                          <span>Stop digest</span>
                        </>
                      ) : (
                        <>
                          <Volume2 size={15} strokeWidth={2} />
                          <span>Speak my day</span>
                        </>
                      )}
                    </button>
                  </div>
                </header>

                {visibleError && (
                <div className="error-banner" role="alert">
                  <AlertCircle size={17} strokeWidth={2} className="error-icon" />
                  <p className="error-text">{visibleError}</p>
                  <button
                    type="button"
                    className="banner-dismiss"
                    onClick={() => {
                      setErrorMessage(null)
                      clearRecorderError()
                    }}
                    aria-label="Dismiss error"
                  >
                    <X size={15} strokeWidth={2} />
                  </button>
                </div>
              )}

              {joinWelcomeToast && (
                <div className="status-banner" role="status">
                  <span className="toast-check-chip" aria-hidden="true">
                    <Check size={12} strokeWidth={2.8} />
                  </span>
                  <span style={{ flex: 1 }}>{joinWelcomeToast}</span>
                  <button
                    type="button"
                    className="banner-dismiss"
                    onClick={() => setJoinWelcomeToast(null)}
                    aria-label="Dismiss welcome message"
                  >
                    <X size={15} strokeWidth={2} />
                  </button>
                </div>
              )}

              {khataUndoToast && (
                <div className="khata-undo-toast" role="status" aria-live="polite">
                  <span className="toast-check-chip" aria-hidden="true">
                    <Check size={12} strokeWidth={2.8} />
                  </span>
                  <span className="khata-undo-text">{khataUndoToast.message}</span>
                  <button
                    type="button"
                    className="khata-undo-btn"
                    onClick={() => void handleUndoKhata()}
                    disabled={isUndoingKhata}
                  >
                    {isUndoingKhata ? (
                      <Loader2 className="icon-spin" size={13} strokeWidth={2} />
                    ) : (
                      <RotateCcw size={13} strokeWidth={2.2} />
                    )}
                    <span>{isUndoingKhata ? 'Undoing...' : 'Undo'}</span>
                  </button>
                  <button
                    type="button"
                    className="banner-dismiss"
                    onClick={clearKhataUndoToast}
                    aria-label="Dismiss khata save notification"
                  >
                    <X size={15} strokeWidth={2} />
                  </button>
                </div>
              )}

              {/* Family targeted notification toasts + tab-open reminder status */}
              {isFamilySpace && currentMember && (
                <section className="family-alerts-bar" aria-label="Your family alerts">
                  <div className="family-alerts-meta">
                    <span className="family-alerts-note">
                      <Bell size={12} strokeWidth={2} />
                      <span>
                        Reminders for {currentMember.name} arrive while this browser tab is open.
                      </span>
                    </span>
                    <button
                      type="button"
                      className={`translate-toggle-btn ${speakAlerts ? 'is-active' : ''}`}
                      onClick={toggleSpeakAlerts}
                      aria-pressed={speakAlerts}
                    >
                      {speakAlerts ? (
                        <Volume2 size={12} strokeWidth={2} />
                      ) : (
                        <VolumeX size={12} strokeWidth={2} />
                      )}
                      <span>{speakAlerts ? 'Speak alerts: on' : 'Speak alerts: off'}</span>
                    </button>
                  </div>

                  {unreadNotifications.length > 0 && (
                    <div className="family-toast-stack" role="status" aria-live="polite">
                      {unreadNotifications.slice(0, 4).map((notif) => (
                        <div key={notif.id} className="family-toast">
                          <button
                            type="button"
                            className="family-toast-btn"
                            onClick={() => void handleFocusNotificationTask(notif)}
                          >
                            <BellRing size={14} strokeWidth={2} className="briefing-icon" />
                            <span className="family-toast-text">{notif.message}</span>
                          </button>
                          <button
                            type="button"
                            className="replay-chip"
                            onClick={() => void handleMarkNotificationRead(notif.id)}
                          >
                            <Check size={12} strokeWidth={2.3} />
                            <span>Mark read</span>
                          </button>
                        </div>
                      ))}
                    </div>
                  )}
                </section>
              )}

              {/* Family member filter chips row (before Morning briefing in Family spaces) */}
              {isFamilySpace && (
                <FamilyMembersBar
                  members={familyMembers}
                  tasks={tasks}
                  selectedMemberId={selectedMemberFilterId}
                  currentMemberId={currentMember?.id ?? null}
                  onSelectMember={setSelectedMemberFilterId}
                />
              )}

              {/* 1. Morning briefing */}
              <BriefingPanel
                profile={activeProfile}
                briefing={briefingData}
                isLoading={isBriefingLoading}
                isRecording={isRecording}
                error={briefingError}
                isPlaying={activeAudioKind === 'briefing'}
                segmentIndex={segmentIndex}
                segmentTotal={segmentTotal}
                autoplayBlocked={autoplayBlocked}
                onGenerateBriefing={() => void handleMorningBriefing()}
                onToggleAudio={() => {
                  if (!briefingData) return
                  if (activeAudioKind === 'briefing') {
                    stopAudio()
                  } else {
                    const segs =
                      briefingData.audio_segments && briefingData.audio_segments.length > 0
                        ? briefingData.audio_segments
                        : briefingData.audio_base64
                          ? [briefingData.audio_base64]
                          : []
                    if (segs.length > 0) {
                      void playAudioSegments(segs, briefingData.audio_mime_type, 'briefing')
                    }
                  }
                }}
              />

              {digestBanner && (
                <motion.div
                  className="digest-banner"
                  initial={{ opacity: 0, y: -6 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ duration: 0.18 }}
                >
                  <div className="digest-banner-body">
                    <div className="digest-banner-header">
                      <Volume2 size={15} strokeWidth={2} />
                      <span className="digest-banner-label">Daily digest</span>
                      {digestBanner.cached && (
                        <span className="briefing-meta-tag">cached audio</span>
                      )}
                    </div>
                    <p className="digest-banner-text">{digestBanner.text}</p>
                  </div>

                  <div className="digest-banner-actions">
                    {digestBanner.audioBase64 && (
                      <button
                        type="button"
                        className="replay-chip"
                        onClick={() => {
                          if (activeAudioKind === 'digest') {
                            stopAudio()
                          } else if (digestBanner.audioBase64) {
                            void playBase64Audio(
                              digestBanner.audioBase64,
                              digestBanner.audioMimeType,
                              'digest',
                            )
                          }
                        }}
                      >
                        {activeAudioKind === 'digest' ? 'Stop' : 'Replay'}
                      </button>
                    )}
                    <button
                      type="button"
                      className="banner-dismiss"
                      onClick={() => {
                        if (activeAudioKind === 'digest') stopAudio()
                        setDigestBanner(null)
                      }}
                      aria-label="Close daily digest"
                    >
                      <X size={15} strokeWidth={2} />
                    </button>
                  </div>
                </motion.div>
              )}

              {/* 2. Capture dock */}
              <CaptureDock
                key={activeProfile.id}
                profileId={activeProfile.id}
                profileKind={activeProfile.kind}
                businessType={activeProfile.business_type}
                familyMembers={isFamilySpace ? familyMembers : []}
                pendingFamilyProposal={isFamilySpace ? pendingFamilyProposal : null}
                isConfirmingFamilyProposal={isConfirmingFamilyProposal}
                pendingKhataProposal={isBusinessSpace ? pendingKhataProposal : null}
                isConfirmingKhataProposal={isConfirmingKhataProposal}
                isRecording={isRecording}
                isProcessing={isProcessing}
                elapsedMs={elapsedMs}
                isSupported={isSupported}
                lastCapture={
                  lastCapture
                    ? {
                        transcript: lastCapture.transcript,
                        languageCode: lastCapture.languageCode,
                        confirmationText: lastCapture.confirmationText,
                        hasAudio: Boolean(lastCapture.audioBase64),
                        fallbackUsed: lastCapture.fallbackUsed,
                        ttsWarning: lastCapture.ttsWarning,
                        intentLabel: lastCapture.intentLabel,
                        unmatchedAssignees: lastCapture.unmatchedAssignees,
                        source: lastCapture.source,
                      }
                    : null
                }
                isPlayingConfirmation={activeAudioKind === 'confirmation'}
                autoplayBlocked={autoplayBlocked}
                onStartRecording={() => {
                  stopAudio()
                  setErrorMessage(null)
                  void startRecording()
                }}
                onStopRecording={stopRecording}
                onSubmitText={handleSubmitText}
                onDocumentSaved={handleDocumentSaved}
                onConfirmFamilyProposal={handleConfirmFamilyProposal}
                onCancelFamilyProposal={handleCancelFamilyProposal}
                onConfirmKhataProposal={handleConfirmKhataProposal}
                onCancelKhataProposal={handleCancelKhataProposal}
                onReplayConfirmation={() => {
                  if (!lastCapture?.audioBase64) return
                  if (activeAudioKind === 'confirmation') {
                    stopAudio()
                  } else {
                    void playBase64Audio(
                      lastCapture.audioBase64,
                      lastCapture.audioMimeType,
                      'confirmation',
                    )
                  }
                }}
              />

              {/* 3. Task board */}
              <TaskBoard
                profileId={activeProfile.id}
                languageMix={activeProfile.language_mix}
                script={activeProfile.script}
                spaceName={activeProfile.name}
                tasks={tasks}
                isFamilySpace={isFamilySpace}
                familyMembers={isFamilySpace ? familyMembers : []}
                currentMemberId={isFamilySpace ? activeMemberId : null}
                selectedMemberId={isFamilySpace ? selectedMemberFilterId : null}
                highlightedTaskId={highlightedTaskId}
                isLoading={isLoadingTasks}
                pendingTaskIds={pendingTaskIds}
                onToggleDone={(task) => void handleToggleDone(task)}
                onUpdateReminder={handleUpdateReminder}
                onDeleteTask={(id) => void handleDeleteTask(id)}
                onMarkCantDo={handleMarkCantDo}
                onClaimTask={handleClaimTask}
              />

              {/* 4. Long-term Goals (all spaces) */}
              <GoalsPanel
                goals={goals}
                isLoading={isLoadingGoals}
                pendingGoalIds={pendingGoalIds}
                onUpdateStatus={handleUpdateGoalStatus}
                onDeleteGoal={handleDeleteGoal}
              />

              {/* 4. Grocery checklist below board for Family spaces */}
              {isFamilySpace && (
                <GroceryPanel
                  spaceName={activeProfile.name}
                  items={groceryItems}
                  isLoading={isLoadingGrocery}
                  onAddItem={handleAddGrocery}
                  onToggleDone={handleToggleGroceryDone}
                  onDeleteItem={handleDeleteGrocery}
                  onClearDone={handleClearDoneGroceries}
                />
              )}

              {/* 4. Khata below board for business spaces */}
              {activeProfile.kind === 'business' && (
                <KhataPanel
                  profileName={activeProfile.name}
                  entries={ledgerEntries}
                  summary={ledgerSummary}
                  isLoading={isLoadingLedger}
                  onAddEntry={handleAddLedgerEntry}
                  onDeleteEntry={handleDeleteLedgerEntry}
                  onDraftReminder={handleDraftDuesReminder}
                />
              )}
              </>
            )}
          </main>
        </div>

        {/* Mobile/tablet bottom tab bar (< 1024px) with raised center capture orb + Profile/Exit access */}
        <nav className="mobile-bottom-bar" aria-label="Mobile navigation">
          <button
            type="button"
            className={`mobile-tab-btn ${effectiveView === 'home' && activeHomeSection !== 'goals' ? 'is-active' : ''}`}
            onClick={() => navigateHomeSection('home')}
          >
            <LayoutGrid size={19} strokeWidth={1.9} />
            <span>Board</span>
          </button>

          <button
            type="button"
            className={`mobile-tab-btn ${effectiveView === 'home' && activeHomeSection === 'goals' ? 'is-active' : ''}`}
            onClick={() => navigateHomeSection('goals')}
          >
            <Target size={19} strokeWidth={1.9} />
            <span>Goals</span>
          </button>

          <button
            type="button"
            className={`mobile-center-mic ${isRecording ? 'is-recording' : ''} ${isProcessing ? 'is-processing' : ''}`}
            disabled={isProcessing || (!isRecording && !isSupported)}
            aria-label={
              isRecording
                ? 'Stop recording and sort'
                : isProcessing
                  ? 'Sorting your voice note'
                  : 'Tap to rambl'
            }
            onClick={triggerVoiceCapture}
          >
            {isProcessing ? (
              <Loader2 className="icon-spin" size={22} strokeWidth={2.2} />
            ) : isRecording ? (
              <Square size={18} fill="currentColor" strokeWidth={2} />
            ) : (
              <Mic size={22} strokeWidth={2} />
            )}
          </button>

          <button
            type="button"
            className={`mobile-tab-btn ${effectiveView === 'settings' || effectiveView === 'privacy' ? 'is-active' : ''}`}
            onClick={() => openWorkspaceView('settings')}
          >
            <User size={19} strokeWidth={1.9} />
            <span>Profile</span>
          </button>

          <button
            type="button"
            className={`mobile-tab-btn ${effectiveView === 'admin' ? 'is-active' : ''}`}
            onClick={() =>
              openWorkspaceView(effectiveView === 'admin' ? 'home' : 'admin')
            }
            disabled={isRecording}
          >
            <SlidersHorizontal size={19} strokeWidth={1.9} />
            <span>Admin</span>
          </button>
        </nav>

        <ExitWorkspaceDialog
          open={showExitDialog}
          spaceName={activeProfile.name}
          onCancel={() => setShowExitDialog(false)}
          onConfirm={handleConfirmExitWorkspace}
        />
      </div>
    </MotionConfig>
  )
}
