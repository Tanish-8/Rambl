type RamblLogoVariant = 'navy' | 'white' | 'circle'

interface RamblLogoProps {
  variant?: RamblLogoVariant
  size?: number
  className?: string
}

// Tall open cursive loop on left + bolder check tick on right (matches demo video mark)
const CURSIVE_LOOP_PATH =
  'M 29.2 9.8 C 24.6 2.2 12.0 4.2 6.8 15.8 C 2.5 25.2 5.2 34.4 13.8 33.6 C 22.4 32.8 30.2 22.6 28.2 17.2 C 26.4 12.6 20.4 15.0 19.4 23.6 C 18.4 32.6 22.6 39.8 28.0 38.8 C 30.4 38.3 31.8 37.0 32.8 35.8'

const BOLD_CHECK_PATH = 'M 33.8 24.2 L 38.4 31.6 Q 45.8 21.8 56.8 11.2'

export function RamblLogo({
  variant = 'navy',
  size = 32,
  className,
}: RamblLogoProps) {
  const classes = className ? `rambl-logo ${className}` : 'rambl-logo'

  if (variant === 'circle') {
    return (
      <svg
        className={classes}
        width={size}
        height={size}
        viewBox="0 0 64 64"
        fill="none"
        xmlns="http://www.w3.org/2000/svg"
        aria-hidden="true"
      >
        <circle cx="32" cy="32" r="32" fill="var(--ink)" />
        <g transform="translate(7.4, 14.3) scale(0.80)">
          <path
            d={CURSIVE_LOOP_PATH}
            stroke="var(--white)"
            strokeWidth="3.5"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
          <path
            d={BOLD_CHECK_PATH}
            stroke="var(--white)"
            strokeWidth="5.0"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </g>
      </svg>
    )
  }

  const width = Math.round((size * 62) / 44)
  const strokeColor = variant === 'white' ? 'var(--white)' : 'var(--ink)'

  return (
    <svg
      className={classes}
      width={width}
      height={size}
      viewBox="0 0 62 44"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden="true"
    >
      <path
        d={CURSIVE_LOOP_PATH}
        stroke={strokeColor}
        strokeWidth="3.0"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
      <path
        d={BOLD_CHECK_PATH}
        stroke={strokeColor}
        strokeWidth="4.6"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
