interface SpinnerProps {
  size?: 'sm' | 'md' | 'lg'
  color?: 'teal' | 'white' | 'slate'
  className?: string
}

const sizeMap = { sm: 'w-4 h-4', md: 'w-8 h-8', lg: 'w-12 h-12' }
const colorMap = { teal: 'border-teal-600 border-t-transparent', white: 'border-white border-t-transparent', slate: 'border-slate-400 border-t-transparent' }

export default function LoadingSpinner({ size = 'md', color = 'teal', className = '' }: SpinnerProps) {
  return (
    <div className={`${sizeMap[size]} rounded-full border-2 animate-spin ${colorMap[color]} ${className}`} />
  )
}

export function PageLoader() {
  return (
    <div className="flex items-center justify-center min-h-screen bg-slate-50">
      <div className="flex flex-col items-center gap-3">
        <LoadingSpinner size="lg" />
        <p className="text-sm text-slate-500">Loading...</p>
      </div>
    </div>
  )
}
