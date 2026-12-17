import { useEffect, useMemo, useState, type ReactNode } from 'react'
import type { UserPreferences } from '@/types/preferences'
import { FinanceContext, type FinanceContextValue } from './financeContext'

const defaultPreferences: UserPreferences = {
  currency: 'INR',
  theme: 'light',
  budgetAlerts: true,
  weeklySummary: false,
}

function readPreferences(): UserPreferences {
  if (typeof localStorage === 'undefined') return defaultPreferences
  try {
    const saved = localStorage.getItem('vibewealth-preferences')
    if (!saved) return defaultPreferences
    const parsed: Partial<UserPreferences> = JSON.parse(saved)
    return {
      currency: 'INR',
      theme: parsed.theme === 'dark' ? 'dark' : 'light',
      budgetAlerts: typeof parsed.budgetAlerts === 'boolean' ? parsed.budgetAlerts : defaultPreferences.budgetAlerts,
      weeklySummary: typeof parsed.weeklySummary === 'boolean' ? parsed.weeklySummary : defaultPreferences.weeklySummary,
    }
  } catch {
    return defaultPreferences
  }
}

export function FinanceProvider({ children }: { children: ReactNode }) {
  const [preferences, setPreferences] = useState(readPreferences)
  useEffect(() => {
    document.documentElement.classList.toggle('dark', preferences.theme === 'dark')
    try {
      localStorage.setItem('vibewealth-preferences', JSON.stringify(preferences))
    } catch {
      // Preferences remain usable for this session when browser storage is unavailable.
    }
  }, [preferences])
  const value = useMemo<FinanceContextValue>(() => ({
    preferences,
    updatePreferences: (changes) => setPreferences((current) => ({ ...current, ...changes, currency: 'INR' })),
  }), [preferences])
  return <FinanceContext.Provider value={value}>{children}</FinanceContext.Provider>
}
