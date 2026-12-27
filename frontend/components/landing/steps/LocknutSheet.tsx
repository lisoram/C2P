/** The locknut's drawing on the hero's red sheet: front view and section, without its values. */

const SHEET = { width: 420, height: 280 };
export { SHEET };

const hatch = Array.from({ length: 5 }, (_, i) => i * 9);

export default function LocknutSheet() {
  return (
    <svg width={SHEET.width} height={SHEET.height} viewBox={`0 0 ${SHEET.width} ${SHEET.height}`} className="block text-ink" fill="none" stroke="currentColor">
      <defs>
        <radialGradient id="locknut-sheet" r="0.75">
          <stop offset="0" stopColor="#cf2424" />
          <stop offset="1" stopColor="#9f1719" />
        </radialGradient>
        <pattern id="locknut-grid" width="14" height="14" patternUnits="userSpaceOnUse">
          <path d="M14 0H0V14" strokeWidth="0.6" opacity="0.14" />
        </pattern>
        <clipPath id="locknut-cut">
          <path d="M307 65h40v22h-40zM307 203h40v22h-40z" />
        </clipPath>
      </defs>
      <rect width="100%" height="100%" rx="3" fill="url(#locknut-sheet)" stroke="none" />
      <rect width="100%" height="100%" fill="url(#locknut-grid)" stroke="none" />
      <rect x="8" y="8" width="404" height="264" strokeWidth="1" opacity="0.6" />
      {/* front view: 4 px to a mm */}
      <g strokeWidth="1.7">
        <circle cx="150" cy="145" r="80" />
        <circle cx="150" cy="145" r="57" />
        <path d="M150 84a61 61 0 1 1-61 61" strokeWidth="0.9" />
      </g>
      <path d="M58 145h184M150 53v184" strokeWidth="0.7" strokeDasharray="12 4 2 4" opacity="0.65" />
      {/* section */}
      <g strokeWidth="1.7">
        <path d="M311 65h32l4 4v152l-4 4h-32l-4-4V69z" />
        <path d="M307 87h40M307 203h40" />
      </g>
      <g clipPath="url(#locknut-cut)" strokeWidth="0.8" opacity="0.8">
        {hatch.map((x) => (
          <path key={x} d={`M${292 + x * 1.2} 90l30-30M${292 + x * 1.2} 228l30-30`} />
        ))}
      </g>
      <path d="M295 145h64" strokeWidth="0.7" strokeDasharray="12 4 2 4" opacity="0.65" />
      {/* dimension and leader lines */}
      <g strokeWidth="0.9" opacity="0.9">
        <path d="M150 65H52M150 225H52M58 65v62M58 153v72" />
        <path d="M307 230v14M347 230v14M307 238h40" />
        <path d="M193 102l22-56h14M190 191l20 45h6" />
      </g>
    </svg>
  );
}
