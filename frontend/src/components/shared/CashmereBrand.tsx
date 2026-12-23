export function CashmereBrand({ large = false }: { large?: boolean }) {
  return (
    <>
      <img src="/favicon.svg" alt="" className={large ? 'size-10' : 'size-8 shrink-0'} />
      <span className={large
        ? 'text-xl font-semibold tracking-tight'
        : 'whitespace-nowrap text-[17px] font-semibold tracking-[-0.7px] text-sidebar-foreground group-data-[collapsible=icon]:hidden'}>
        Cash<span className="font-normal text-primary">mere</span>
      </span>
    </>
  )
}
