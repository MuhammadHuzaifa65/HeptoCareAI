import { ReactNode } from 'react'

type BadgeColor = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

interface BadgeProps {
  color?: BadgeColor
  children: ReactNode
  className?: string
}

const colorMap: Record<BadgeColor, string> = {
  success: 'bg-green-100 text-green-800',
  warning: 'bg-amber-100 text-amber-800',
  danger: 'bg-red-100 text-red-800',
  info: 'bg-blue-100 text-blue-800',
  neutral: 'bg-slate-100 text-slate-700',
}

export default function Badge({ color = 'neutral', children, className = '' }: BadgeProps) {
  return (
    <span className={`inline-flex items-center gap-1 px-2.5 py-0.5 rounded-full text-xs font-medium ${colorMap[color]} ${className}`}>
      {children}
    </span>
  )
}
