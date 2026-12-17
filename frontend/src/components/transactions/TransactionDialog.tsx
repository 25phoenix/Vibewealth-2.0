import { useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { NamedSelect } from '@/components/shared/NamedSelect'
import { Textarea } from '@/components/ui/textarea'
import { FormField } from '@/components/shared/FormField'
import { useAccountCategoryData } from '@/hooks/accountCategoryContext'
import { classifyTransactionCreateOutcome } from '@/services/api/transactionOutcome'
import { ResolvedOperationConflictError } from '@/services/api/transactionsApi'
import { createTransactionOperationKey } from '@/services/api/transactionsApi'
import { PendingOperationStorageError } from '@/services/api/pendingTransactionOperation'
import { getTodayDateKey, isValidDateKey } from '@/lib/format'
import { parseAmountToPaise } from '@/lib/money'
import type { TransactionDto, TransactionCreateInput, ApiTransactionType } from '@/types/api'

interface TransactionDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  onSave: (input: TransactionCreateInput, idempotencyKey: string) => Promise<void>
  isSaving?: boolean
  initial?: TransactionDto
  recoveryOperationKey?: string | null
}

export function TransactionDialog({ initial, open, onOpenChange, onSave, isSaving = false, recoveryOperationKey = null }: TransactionDialogProps) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-lg">
        {open && <TransactionForm initial={initial} onCancel={() => onOpenChange(false)} onSave={onSave} isSaving={isSaving} recoveryOperationKey={recoveryOperationKey} />}
      </DialogContent>
    </Dialog>
  )
}

export function TransactionForm({ initial, onCancel, onSave, isSaving, recoveryOperationKey = null }: {
  onCancel: () => void
  onSave: (input: TransactionCreateInput, idempotencyKey: string) => Promise<void>
  isSaving: boolean
  initial?: TransactionDto
  recoveryOperationKey?: string | null
}) {
  const { accounts, categories } = useAccountCategoryData()
  const today = getTodayDateKey()
  const defaultAccount = accounts.data.find((account) => account.is_default) ?? accounts.data[0]
  const [description, setDescription] = useState(initial?.description ?? '')
  const [amount, setAmount] = useState(initial ? String(initial.amount_paise).padStart(3, '0').replace(/(..)$/, '.$1') : '')
  const [type, setType] = useState<ApiTransactionType>(initial?.transaction_type ?? 'expense')
  const [chosenAccount, setAccountId] = useState(initial?.account_id)
  const accountId = chosenAccount ?? defaultAccount?.id ?? ''
  const [chosenCategory, setCategoryId] = useState(initial?.category_id)
  const [date, setDate] = useState(initial?.transaction_date ?? today)
  const [notes, setNotes] = useState(initial?.notes ?? '')
  const [error, setError] = useState('')
  const [operation, setOperation] = useState<{ input: TransactionCreateInput; key: string } | null>(null)
  const [outcomeUncertain, setOutcomeUncertain] = useState(false)
  const selectedAccount = accounts.data.find((account) => account.id === accountId)
  const matchingCategories = categories.data.filter((item) => item.transaction_type === type)
  const categoryId = chosenCategory ?? matchingCategories[0]?.id ?? ''

  const handleSubmit = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (isSaving) return
    if (operation && outcomeUncertain) {
      await submitOperation(operation)
      return
    }
    const amountPaise = parseAmountToPaise(amount)
    const selectedCategory = categories.data.find((item) => item.id === categoryId)
    if (!description.trim()) return setError('Enter a description for this transaction.')
    if (description.trim().length > 120) return setError('Use 120 characters or fewer for the description.')
    if (amountPaise === null) return setError('Enter a positive amount with no more than two decimal places and within the supported limit.')
    if (!selectedAccount) return setError('Choose one of your accounts.')
    if (!selectedCategory || selectedCategory.transaction_type !== type) return setError('Choose an active category that matches this transaction type.')
    if (!isValidDateKey(date)) return setError('Choose a valid transaction date.')
    if (date > today) return setError('Transaction date cannot be in the future.')
    if (date < selectedAccount.opening_balance_as_of) return setError('Transaction date cannot be before the account opening date.')

    const nextOperation = {
      input: {
        account_id: selectedAccount.id,
        category_id: selectedCategory.id,
        transaction_type: type,
        amount_paise: amountPaise,
        description: description.trim(),
        transaction_date: date,
        ...(notes.trim() ? { notes: notes.trim() } : {}),
      },
      key: recoveryOperationKey ?? createTransactionOperationKey(),
    }
    setOperation(nextOperation)
    await submitOperation(nextOperation)
  }

  const submitOperation = async (current: { input: TransactionCreateInput; key: string }) => {
    try {
      await onSave(current.input, current.key)
      setOperation(null)
      setOutcomeUncertain(false)
      setError('')
    } catch (saveError) {
      if (initial) {
        setError(saveError instanceof Error ? saveError.message : 'Check history before retrying.')
        return
      }
      if (saveError instanceof PendingOperationStorageError) {
        setOperation(null)
        setOutcomeUncertain(false)
        setError(saveError instanceof Error ? saveError.message : 'The transaction was rejected.')
        return
      }
      if (saveError instanceof ResolvedOperationConflictError) {
        setOperation(null)
        setOutcomeUncertain(false)
        setError('A previous transaction was saved with different details. It has been recovered. Review the transaction history before submitting again; the next submission will use a new operation.')
        return
      }
      const outcome = classifyTransactionCreateOutcome(saveError)
      const ambiguous = outcome === 'uncertain' || outcome === 'idempotency-conflict' || outcome === 'unauthorized'
      if (ambiguous) {
        setOutcomeUncertain(true)
        setError(saveError instanceof Error && 'status' in saveError && saveError.status === 408
          ? 'The request timed out. It may have been saved; retry the same submission below and do not create it again.'
          : 'We could not confirm whether this transaction was saved. Retry the same submission below; do not create it again.')
      } else {
        setOperation(null)
        setOutcomeUncertain(false)
        setError(saveError instanceof Error ? saveError.message : 'The transaction was rejected.')
      }
    }
  }

  const fieldsDisabled = isSaving || outcomeUncertain

  return (
    <>
      <DialogHeader>
        <DialogTitle>{initial ? 'Edit transaction' : 'Add transaction'}</DialogTitle>
        <DialogDescription>Record an income or expense on one of your accounts.</DialogDescription>
      </DialogHeader>
      <form onSubmit={handleSubmit} className="grid min-w-0 grid-cols-1 gap-4" noValidate>
        <FormField id="transaction-description" label="Description">
          <Input id="transaction-description" value={description} onChange={(event) => setDescription(event.target.value)} maxLength={120} autoFocus disabled={fieldsDisabled} />
        </FormField>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField id="transaction-amount" label="Amount (INR)">
            <Input id="transaction-amount" type="text" inputMode="decimal" value={amount} onChange={(event) => setAmount(event.target.value)} placeholder="0.00" disabled={fieldsDisabled} />
          </FormField>
          <FormField id="transaction-type" label="Type">
            <NamedSelect id="transaction-type" value={type} disabled={fieldsDisabled}
              options={[{ id: 'expense', name: 'Expense' }, { id: 'income', name: 'Income' }]}
              onChange={(value) => {
                if (value !== 'income' && value !== 'expense') return
                setType(value)
                setCategoryId(undefined)
                setError('')
              }}
            />
          </FormField>
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <FormField id="transaction-account" label="Account">
            <NamedSelect id="transaction-account" value={accountId} onChange={setAccountId}
              disabled={fieldsDisabled || accounts.status !== 'success'}
              placeholder={accounts.status === 'loading' ? 'Loading accounts…' : 'Select an account'}
              options={accounts.data.map((account) => ({ ...account, detail: account.is_default ? 'Default' : undefined }))}
            />
          </FormField>
          <FormField id="transaction-category" label="Category">
            <NamedSelect id="transaction-category" value={categoryId} onChange={setCategoryId}
              disabled={fieldsDisabled || categories.status !== 'success'}
              placeholder={categories.status === 'loading' ? 'Loading categories…' : 'Select a category'}
              options={matchingCategories}
            />
          </FormField>
        </div>
        <FormField id="transaction-date" label="Date">
          <Input id="transaction-date" type="date" min={selectedAccount?.opening_balance_as_of} max={today} value={date} onChange={(event) => setDate(event.target.value)} disabled={fieldsDisabled} />
        </FormField>
        <FormField id="transaction-notes" label="Notes" hint="Optional">
          <Textarea id="transaction-notes" value={notes} onChange={(event) => setNotes(event.target.value)} rows={3} maxLength={4000} disabled={fieldsDisabled} />
        </FormField>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <DialogFooter className="-mx-4 -mb-4">
          <Button type="button" variant="outline" onClick={onCancel} disabled={isSaving}>Cancel</Button>
          <Button type="submit" disabled={isSaving || (!outcomeUncertain && (accounts.status !== 'success' || categories.status !== 'success'))}>{isSaving ? 'Saving…' : outcomeUncertain ? 'Retry same transaction' : initial ? 'Save changes' : 'Add transaction'}</Button>
        </DialogFooter>
      </form>
    </>
  )
}
