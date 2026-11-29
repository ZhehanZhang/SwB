import { useId } from "react"
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import { ChevronDown } from "lucide-react"
import { DataState } from "@/components/data-state"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { sessionQuery } from "@/lib/api"
import { chatRoutingQuery, saveChatMain, type ChatMain, type ChatMainChange, type ChatTarget } from "@/lib/chat-routing"
import { cn } from "@/lib/utils"

function AnswerRow({ name, label, main, targets, level, inherited, disabled, onChange }: {
  name: string; label: string; main: ChatMain | null; targets: ChatTarget[]
  level: "chat" | "space"; inherited: string; disabled: boolean; onChange: (target: string) => void
}) {
  const valueId = useId()
  const value = main?.level === level ? main.target : ""
  return (
    <div className="grid min-h-row grid-cols-connection items-center gap-3 border-b py-2.5">
      <span className={cn("min-w-0 wrap-anywhere", level === "chat" ? "ps-3" : "text-label-sm")}>{name}</span>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button variant="outline" size="sm" aria-label={label} aria-describedby={valueId} disabled={disabled}
            className="min-h-8 max-w-full justify-between justify-self-start gap-2 px-2 [&_svg]:size-3.5">
            <span id={valueId} className="truncate">{main?.name || inherited}</span>
            <ChevronDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="max-w-channel-menu">
          <DropdownMenuRadioGroup value={value} onValueChange={onChange}>
            <DropdownMenuRadioItem value="">{inherited}</DropdownMenuRadioItem>
            {targets.map(target => (
              <DropdownMenuRadioItem key={target.slug} value={target.slug} textValue={target.name}>
                <span className="truncate">{target.name}</span>
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  )
}

export function ChatRouting({ block: blockName }: { block: string }) {
  const result = useQuery(chatRoutingQuery)
  const { data: session } = useQuery(sessionQuery)
  const client = useQueryClient()
  const csrf = session?.csrf ?? null
  const save = useMutation({
    mutationFn: (change: ChatMainChange) => saveChatMain(change, csrf),
    onSuccess: async updated => {
      await client.cancelQueries({ queryKey: chatRoutingQuery.queryKey, exact: true })
      client.setQueryData(chatRoutingQuery.queryKey, old => old && ({
        ...old, blocks: old.blocks.map(block => block.block === updated.block ? updated : block),
      }))
    },
  })
  if (result.isError && !result.data) return <DataState kind="error" message="Chat routing unavailable" onRetry={() => void result.refetch()} />
  const block = result.data?.blocks.find(entry => entry.block === blockName)
  if (!block || !result.data || block.spaces.length === 0) return null

  const direct = block.caps.direct_only
  const spaces = direct ? block.spaces.slice(0, 1) : block.spaces
  const targets = result.data.targets
  const disabled = !csrf || save.isPending

  return (
    <section aria-label="Answers here" className={direct ? "max-w-120" : "max-w-180 space-y-4"} aria-busy={save.isPending}>
      {!direct && <h2 className="text-heading-md">Answers here</h2>}
      {spaces.map(({ space, main, chats }) => (
        <div key={space}>
          <AnswerRow name={direct ? "Answers here" : space} label={direct ? "Answers here" : `Answers here in ${space}`}
            main={main} targets={targets} level="space" inherited="Default agent" disabled={disabled}
            onChange={target => save.mutate({ block: blockName, space, chat: "", target })} />
          {!direct && chats.map(({ chat, name, main }) => (
            <AnswerRow key={chat} name={name || chat} label={`Answers here in ${name || chat}`}
              main={main} targets={targets} level="chat" inherited="Space default" disabled={disabled}
              onChange={target => save.mutate({ block: blockName, space, chat, target })} />
          ))}
        </div>
      ))}
      {save.isError && <p role="alert" className="py-2 text-destructive">Save failed. Try again.</p>}
    </section>
  )
}
