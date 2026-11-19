export function Spinner({
  className = '',
  tone = 'sea',
  label = 'Loading',
}: {
  className?: string
  tone?: 'sea' | 'white' | 'deep'
  label?: string
}) {
  const tones: Record<'sea' | 'white' | 'deep', string> = {
    sea: 'border-sea/25 border-t-sea',
    white: 'border-white/35 border-t-white',
    deep: 'border-deep/20 border-t-deep',
  }

  return (
    <span
      role="status"
      aria-label={label}
      className={`inline-block h-4 w-4 shrink-0 animate-spin rounded-full border-2 motion-reduce:animate-none ${tones[tone]} ${className}`}
    />
  )
}
