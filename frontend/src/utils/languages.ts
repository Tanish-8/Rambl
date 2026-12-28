import type { LanguageMix } from '../types'

export interface LanguageOption {
  value: LanguageMix
  nativeName: string
  englishName: string
  label: string
  adminLabel: string
  code: string
  greeting: string
  voicePromptHint: string
}

export const LANGUAGE_OPTIONS: ReadonlyArray<LanguageOption> = [
  {
    value: 'te-en',
    nativeName: 'తెలుగు',
    englishName: 'Telugu + English',
    label: 'Telugu + English · తెలుగు',
    adminLabel: 'Telugu + English · తెలుగు (te-IN)',
    code: 'te-IN',
    greeting: 'నమస్కారం! మీ రోజువారీ పనులు సహజంగా చెప్పండి — Rambl sort చేస్తుంది.',
    voicePromptHint: 'e.g. "repu morning 9 ki referee ki mail cheyyali, ivvala lab commit"',
  },
  {
    value: 'hi-en',
    nativeName: 'हिन्दी + En',
    englishName: 'Hinglish',
    label: 'Hinglish · हिन्दी + English',
    adminLabel: 'Hinglish · हिन्दी + English (hi-IN)',
    code: 'hi-IN',
    greeting: 'नमस्ते! जो मन में है बोल दीजिए — Rambl सब sort कर देगा।',
    voicePromptHint: 'e.g. "kal subah 9 baje supplier ko call karna hai, aaj 5000 sales hue"',
  },
  {
    value: 'hi',
    nativeName: 'हिन्दी',
    englishName: 'Hindi',
    label: 'Hindi · हिन्दी',
    adminLabel: 'Hindi · हिन्दी (hi-IN)',
    code: 'hi-IN',
    greeting: 'नमस्ते! अपने काम या हिसाब बोलिए — Rambl व्यवस्थित कर देगा।',
    voicePromptHint: 'e.g. "कल सुबह 9 बजे बिल भरना है, आज दुकान का हिसाब लिखना है"',
  },
  {
    value: 'en',
    nativeName: 'English',
    englishName: 'English (India)',
    label: 'English',
    adminLabel: 'English (en-IN)',
    code: 'en-IN',
    greeting: 'Hello! Speak naturally — Rambl sorts tasks, khata, goals, and briefings.',
    voicePromptHint: 'e.g. "Tomorrow 9 AM email advisor, today 5000 counter sales"',
  },
  {
    value: 'ta-en',
    nativeName: 'தமிழ்',
    englishName: 'Tamil + English',
    label: 'Tamil + English · தமிழ்',
    adminLabel: 'Tamil + English · தமிழ் (ta-IN)',
    code: 'ta-IN',
    greeting: 'வணக்கம்! உங்கள் வேலைகளை இயல்பாக சொல்லுங்கள் — Rambl ஒழுங்குபடுத்தும்.',
    voicePromptHint: 'e.g. "nalai morning 9 ku supplier call, inru stock check pannanum"',
  },
  {
    value: 'kn-en',
    nativeName: 'ಕನ್ನಡ',
    englishName: 'Kannada + English',
    label: 'Kannada + English · ಕನ್ನಡ',
    adminLabel: 'Kannada + English · ಕನ್ನಡ (kn-IN)',
    code: 'kn-IN',
    greeting: 'ನಮಸ್ಕಾರ! ನಿಮ್ಮ ಕೆಲಸಗಳನ್ನು ಸಹಜವಾಗಿ ಹೇಳಿ — Rambl ಸಿದ್ಧಪಡಿಸುತ್ತದೆ.',
    voicePromptHint: 'e.g. "naale morning 9 ge supplier call maadbeku, ivattu stock check"',
  },
  {
    value: 'mr-en',
    nativeName: 'मराठी',
    englishName: 'Marathi + English',
    label: 'Marathi + English · मराठी',
    adminLabel: 'Marathi + English · मराठी (mr-IN)',
    code: 'mr-IN',
    greeting: 'नमस्कार! तुमची कामे सहज बोला — Rambl व्यवस्थित लावून देईल.',
    voicePromptHint: 'e.g. "udya sakali 9 la supplier call, aaj 5000 sales zale"',
  },
  {
    value: 'bn-en',
    nativeName: 'বাংলা',
    englishName: 'Bengali + English',
    label: 'Bengali + English · বাংলা',
    adminLabel: 'Bengali + English · বাংলা (bn-IN)',
    code: 'bn-IN',
    greeting: 'নমস্কার! আপনার কাজগুলো স্বাভাবিকভাবে বলুন — Rambl গুছিয়ে দেবে।',
    voicePromptHint: 'e.g. "kaal shokal 9 tay mail pathate hobe, aaj stock order"',
  },
  {
    value: 'gu-en',
    nativeName: 'ગુજરાતી',
    englishName: 'Gujarati + English',
    label: 'Gujarati + English · ગુજરાતી',
    adminLabel: 'Gujarati + English · ગુજરાતી (gu-IN)',
    code: 'gu-IN',
    greeting: 'નમસ્તે! તમારા કામ સહજ રીતે બોલો — Rambl ગોઠવી આપશે.',
    voicePromptHint: 'e.g. "kaale savare 9 vage supplier call, aaje 5000 sales"',
  },
  {
    value: 'pa-en',
    nativeName: 'ਪੰਜਾਬੀ',
    englishName: 'Punjabi + English',
    label: 'Punjabi + English · ਪੰਜਾਬੀ',
    adminLabel: 'Punjabi + English · ਪੰਜਾਬੀ (pa-IN)',
    code: 'pa-IN',
    greeting: 'ਸਤ ਸ੍ਰੀ ਅਕਾਲ! ਆਪਣੇ ਕੰਮ ਕੁਦਰਤੀ ਤੌਰ ਤੇ ਬੋਲੋ — Rambl ਸੈੱਟ ਕਰ ਦੇਵੇਗਾ।',
    voicePromptHint: 'e.g. "kal savere 9 vaje supplier call, ajj stock order karna hai"',
  },
  {
    value: 'ml-en',
    nativeName: 'മലയാളം',
    englishName: 'Malayalam + English',
    label: 'Malayalam + English · മലയാളം',
    adminLabel: 'Malayalam + English · മലയാളം (ml-IN)',
    code: 'ml-IN',
    greeting: 'നമസ്കാരം! നിങ്ങളുടെ കാര്യങ്ങൾ സ്വാഭാവികമായി പറയൂ — Rambl ക്രമീകരിക്കും.',
    voicePromptHint: 'e.g. "naale ravile 9 nu call cheyyanam, innu bill check"',
  },
  {
    value: 'od-en',
    nativeName: 'ଓଡ଼ିଆ',
    englishName: 'Odia + English',
    label: 'Odia + English · ଓଡ଼ିଆ',
    adminLabel: 'Odia + English · ଓଡ଼ିଆ (od-IN)',
    code: 'od-IN',
    greeting: 'ନମସ୍କାର! ଆପଣଙ୍କ କାମ ସହଜରେ କୁହନ୍ତୁ — Rambl ସଜାଇ ଦେବ।',
    voicePromptHint: 'e.g. "kali sakale 9 re supplier call, aji stock check"',
  },
]

const LANGUAGE_LABELS: Record<LanguageMix, string> = Object.fromEntries(
  LANGUAGE_OPTIONS.map((opt) => [opt.value, opt.label]),
) as Record<LanguageMix, string>

export function formatLanguageLabel(mix: LanguageMix): string {
  return LANGUAGE_LABELS[mix] ?? LANGUAGE_LABELS['te-en']
}

export function getLanguageOption(mix: LanguageMix): LanguageOption {
  return LANGUAGE_OPTIONS.find((opt) => opt.value === mix) ?? LANGUAGE_OPTIONS[0]
}
