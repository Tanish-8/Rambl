import type { LanguageMix } from '../types'

export interface LanguageOption {
  value: LanguageMix
  label: string
  adminLabel: string
  code: string
}

export const LANGUAGE_OPTIONS: ReadonlyArray<LanguageOption> = [
  {
    value: 'te-en',
    label: 'Telugu + English · తెలుగు',
    adminLabel: 'Telugu + English · తెలుగు (te-IN)',
    code: 'te-IN',
  },
  {
    value: 'hi-en',
    label: 'Hinglish · हिन्दी + English',
    adminLabel: 'Hinglish · हिन्दी + English (hi-IN)',
    code: 'hi-IN',
  },
  {
    value: 'hi',
    label: 'Hindi · हिन्दी',
    adminLabel: 'Hindi · हिन्दी (hi-IN)',
    code: 'hi-IN',
  },
  {
    value: 'en',
    label: 'English',
    adminLabel: 'English (en-IN)',
    code: 'en-IN',
  },
  {
    value: 'ta-en',
    label: 'Tamil + English · தமிழ்',
    adminLabel: 'Tamil + English · தமிழ் (ta-IN)',
    code: 'ta-IN',
  },
  {
    value: 'kn-en',
    label: 'Kannada + English · ಕನ್ನಡ',
    adminLabel: 'Kannada + English · ಕನ್ನಡ (kn-IN)',
    code: 'kn-IN',
  },
  {
    value: 'mr-en',
    label: 'Marathi + English · मराठी',
    adminLabel: 'Marathi + English · मराठी (mr-IN)',
    code: 'mr-IN',
  },
  {
    value: 'bn-en',
    label: 'Bengali + English · বাংলা',
    adminLabel: 'Bengali + English · বাংলা (bn-IN)',
    code: 'bn-IN',
  },
  {
    value: 'gu-en',
    label: 'Gujarati + English · ગુજરાતી',
    adminLabel: 'Gujarati + English · ગુજરાતી (gu-IN)',
    code: 'gu-IN',
  },
  {
    value: 'pa-en',
    label: 'Punjabi + English · ਪੰਜਾਬੀ',
    adminLabel: 'Punjabi + English · ਪੰਜਾਬੀ (pa-IN)',
    code: 'pa-IN',
  },
  {
    value: 'ml-en',
    label: 'Malayalam + English · മലയാളം',
    adminLabel: 'Malayalam + English · മലയാളം (ml-IN)',
    code: 'ml-IN',
  },
  {
    value: 'od-en',
    label: 'Odia + English · ଓଡ଼ିଆ',
    adminLabel: 'Odia + English · ଓଡ଼ିଆ (od-IN)',
    code: 'od-IN',
  },
]

export const LANGUAGE_LABELS: Record<LanguageMix, string> = Object.fromEntries(
  LANGUAGE_OPTIONS.map((opt) => [opt.value, opt.label]),
) as Record<LanguageMix, string>

export function formatLanguageLabel(mix: LanguageMix): string {
  return LANGUAGE_LABELS[mix] ?? LANGUAGE_LABELS['te-en']
}
