export type RamblLogoVariant = 'navy' | 'white' | 'circle'

interface RamblLogoProps {
  variant?: RamblLogoVariant
  size?: number
  className?: string
}

const SQUIGGLE_CHECK_PATH =
  'M 4 14 C 6 7 13.5 7 13.5 13 C 13.5 19 7.5 20.5 8 15.5 C 8.5 10.5 16 10.5 18 17.5 C 19.2 21.5 20.6 24.4 22.2 25.2 L 39.5 6.5'

const CIRCLE_MARK_PATH =
  'M 5.8 14.9 C 7.0 10.9 11.3 10.9 11.3 14.3 C 11.3 17.7 7.9 18.6 8.2 15.8 C 8.5 12.9 12.7 12.9 13.8 16.9 C 14.5 19.2 15.4 20.8 16.3 21.3 L 26.2 10.6'

export function RamblLogo({
  variant = 'navy',
  size = 28,
  className,
}: RamblLogoProps) {
  const classes = className ? `rambl-logo ${className}` : 'rambl-logo'

  if (variant === 'circle') {
    return (
      <svg
        className={classes}
        width={size}
        height={size}
        viewBox="0 0 32 32"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <circle cx="16" cy="16" r="16" fill="var(--ink)" />
        <path
          d={CIRCLE_MARK_PATH}
          stroke="var(--white)"
          strokeWidth="2.6"
          strokeLinecap="round"
          strokeLinejoin="round"
        />
      </svg>
    )
  }

  const width = Math.round(size * 1.375)
  const strokeColor = variant === 'white' ? 'var(--white)' : 'var(--ink)'

  return (
    <svg
      className={classes}
      width={width}
      height={size}
      viewBox="0 0 44 32"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d={SQUIGGLE_CHECK_PATH}
        stroke={strokeColor}
        strokeWidth="3.4"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
