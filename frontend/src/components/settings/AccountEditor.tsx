import { useContext, useState, type FormEvent } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { DashboardContext } from '@/hooks/dashboardContext'
import { useAccountCategoryData } from '@/hooks/accountCategoryContext'
import { getTodayDateKey } from '@/lib/format'
import { parseAmountToPaise } from '@/lib/money'
import { accountsApi } from '@/services/api/accountsApi'
import type { AccountDto } from '@/types/api'

export function AccountEditor({ account }: { account?: AccountDto }) {
  const dashboard = useContext(DashboardContext)
  const { retryAccounts } = useAccountCategoryData()
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const today = getTodayDateKey()
  const opening = String(account?.opening_balance_paise ?? 0).padStart(3, '0').replace(/(..)$/, '.$1')

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const form = new FormData(event.currentTarget)
    const amount = String(form.get('amount')).trim()
    const paise = /^0+(\.0{1,2})?$/.test(amount) ? 0 : parseAmountToPaise(amount)
    if (paise === null) return setError('Enter a non-negative opening balance with up to two decimal places.')
    const date = String(form.get('date'))
    await save(() => accountsApi.save({
      name: String(form.get('name')).trim(),
      account_type: form.get('type') as AccountDto['account_type'],
      ...(account?.opening_balance_paise === paise ? {} : { opening_balance_paise: paise }),
      ...(account?.opening_balance_as_of === date ? {} : { opening_balance_as_of: date }),
    }, account?.id))
  }

  async function save(action: () => Promise<unknown>) {
    setBusy(true)
    setError('')
    try {
      await action()
      setOpen(false)
      void retryAccounts()
      void dashboard?.retry()
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Check your accounts before retrying.')
    } finally { setBusy(false) }
  }

  return <div className="my-3 grid gap-2 text-sm">
    {!open && <Button className="justify-self-start" size="sm" variant="outline" onClick={() => setOpen(true)}>{account ? 'Edit account' : 'Add account'}</Button>}
    {open && <form onSubmit={submit} className="grid gap-3 rounded-xl border p-4">
      <label>Name<Input required name="name" maxLength={100} defaultValue={account?.name} /></label>
      <label>Type<select name="type" defaultValue={account?.account_type ?? 'bank'} className="ml-3 rounded border bg-background p-2">
        <option value="bank">Bank</option><option value="cash">Cash</option><option value="wallet">Wallet</option>
      </select></label>
      <label>Opening balance (₹)<Input required name="amount" inputMode="decimal" defaultValue={opening} /></label>
      <label>Opening date<Input required name="date" type="date" max={today} defaultValue={account?.opening_balance_as_of ?? today} /></label>
      {account && <p className="text-muted-foreground">Opening details and archival are locked after the first transaction or goal entry.</p>}
      <div className="flex flex-wrap gap-2">
        <Button disabled={busy} type="submit">Save account</Button>
        <Button disabled={busy} type="button" variant="outline" onClick={() => { setOpen(false); setError('') }}>Cancel</Button>
        {account && !account.is_default && <Button disabled={busy} type="button" variant="destructive" onClick={() => {
          if (window.confirm('Archive ' + account.name + ' and exclude its balance from totals?')) void save(() => accountsApi.archive(account.id))
        }}>Archive</Button>}
      </div>
    </form>}
    {error && <p role="alert" className="text-destructive">{error}</p>}
  </div>
}
