import { useState } from "react"
import { ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"

type SelectProps = {
  label: string
  options: readonly { value: string; label: string }[]
  name?: string
  disabled?: boolean
  className?: string
} & (
  | { value: string; onValueChange: (value: string) => void; defaultValue?: never }
  | { defaultValue: string; value?: never; onValueChange?: never }
)

export function Select({ label, options, name, disabled, className, value, defaultValue, onValueChange }: SelectProps) {
  const [draft, setDraft] = useState(defaultValue)
  const selected = options.find((option) => option.value === (value ?? draft)) ?? options[0]

  return (
    <DropdownMenu modal={false}>
      {name && <input type="hidden" name={name} value={selected?.value ?? ""} disabled={disabled} />}
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className={cn("min-h-9 min-w-0 justify-between", className)}
          aria-label={selected ? `${label} ${selected.label}` : label} disabled={disabled}>
          <span className="truncate">{selected?.label}</span>
          <ChevronDown aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="max-w-xs">
        <DropdownMenuRadioGroup value={selected?.value} onValueChange={onValueChange ?? setDraft}>
          {options.map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value}>
              <span className="min-w-0 wrap-anywhere">{option.label}</span>
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
