import { createContext } from 'react'
import type { UserPreferences } from '@/types/preferences'

export interface FinanceContextValue {
  preferences: UserPreferences
  updatePreferences: (changes: Partial<UserPreferences>) => void
}

export const FinanceContext = createContext<FinanceContextValue | null>(null)
