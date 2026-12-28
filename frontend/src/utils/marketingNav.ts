export type MarketingPage = 'home' | 'how-it-works' | 'languages' | 'privacy' | 'demo'

const HASH_TO_PAGE: Record<string, MarketingPage> = {
  '': 'home',
  '#': 'home',
  '#home': 'home',
  '#how-it-works': 'how-it-works',
  '#languages': 'languages',
  '#privacy': 'privacy',
  '#demo': 'demo',
}

export const PAGE_TO_HASH: Record<MarketingPage, string> = {
  home: '',
  'how-it-works': '#how-it-works',
  languages: '#languages',
  privacy: '#privacy',
  demo: '#demo',
}

export function readMarketingPageFromHash(): MarketingPage {
  if (typeof window === 'undefined') return 'home'
  const normalized = window.location.hash.trim().toLowerCase()
  return HASH_TO_PAGE[normalized] ?? 'home'
}

export function writeMarketingPageHash(page: MarketingPage): void {
  if (typeof window === 'undefined') return
  const targetHash = PAGE_TO_HASH[page]
  if (targetHash) {
    if (window.location.hash.toLowerCase() !== targetHash) {
      window.location.hash = targetHash
    }
  } else if (window.location.hash) {
    window.history.pushState(null, '', `${window.location.pathname}${window.location.search}`)
  }
  window.scrollTo({ top: 0, behavior: 'smooth' })
}
