import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select'

interface NamedSelectProps {
  id?: string
  ariaLabel?: string
  options: { id: string; name: string; detail?: string }[]
  value: string
  onChange: (value: string) => void
  placeholder?: string
  disabled?: boolean
}

export function NamedSelect({ id, ariaLabel, options, value, onChange, placeholder, disabled }: NamedSelectProps) {
  const selected = options.find((option) => option.id === value)
  const items = options.map((option) => ({ value: option.id, label: option.name }))

  // An unknown value would otherwise be rendered verbatim by Base UI.
  return (
    <Select items={items} value={selected?.id ?? null} disabled={disabled}
      onValueChange={(next) => { if (next !== null) onChange(next) }}>
      <SelectTrigger id={id} aria-label={ariaLabel} className="w-full" title={selected?.name}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {options.map((option) => (
          <SelectItem key={option.id} value={option.id}>
            {option.name}{option.detail && ` · ${option.detail}`}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  )
}
