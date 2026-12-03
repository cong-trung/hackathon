// Christmas snowfall for the auth backdrop (December edition of the old twinkling
// starfield). Flakes are generated from a fixed seed so the layout is identical on
// every render, and each one animates three things on two nested layers: a slow
// side-to-side sway, a downward fall, and its own spin. Keeping the transforms on
// separate elements stops the fall and the sway from overwriting each other.
const FLAKE_COUNT = 64;
const GLOW_EVERY = 8; // every eighth flake is a warm gold sparkle

function mulberry32(seed) {
    let state = seed;
    return () => {
        state = (state + 0x6d2b79f5) | 0;
        let t = Math.imul(state ^ (state >>> 15), 1 | state);
        t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
        return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
    };
}

const random = mulberry32(20251225);

const FLAKES = Array.from({ length: FLAKE_COUNT }, (_, index) => ({
    left: random() * 100,
    // The fall travels +/-110vh from this spot, so the flake crosses the screen while the
    // scattered `top` keeps them apart. With motion disabled each flake simply rests here.
    top: random() * 100,
    size: 11 + random() * 19,
    opacity: 0.5 + random() * 0.45,
    fall: 11 + random() * 14,
    sway: 6 + random() * 20,
    swayDuration: 4.5 + random() * 4,
    spin: (random() < 0.5 ? -1 : 1) * (120 + random() * 320),
    fallDelay: -random() * 22,
    swayDelay: -random() * 6,
    glow: index % GLOW_EVERY === 0,
}));

function SnowflakeGlyph() {
    return (
        <svg viewBox="-15 -15 30 30" fill="none" aria-hidden="true" focusable="false"
            stroke="currentColor" strokeWidth="3.1" strokeLinecap="round" strokeLinejoin="round">
            {[0, 60, 120].map((angle) => (
                <g key={angle} transform={`rotate(${angle})`}>
                    <path d="M0 0v-11" />
                    <path d="M0-7l-2.6-2.6M0-7l2.6-2.6" />
                    <path d="M0-11l-2.1-2.1M0-11l2.1-2.1" />
                </g>
            ))}
            <circle cx="0" cy="0" r="1.8" fill="currentColor" stroke="none" />
        </svg>
    );
}

export default function AuthSnowfall() {
    return (
        <div aria-hidden="true" className="auth-snowfall">
            {FLAKES.map((flake, index) => (
                <span
                    key={index}
                    className="auth-snowfall__drift"
                    style={{
                        left: `${flake.left.toFixed(3)}%`,
                        top: `${flake.top.toFixed(3)}%`,
                        '--sway': `${flake.sway.toFixed(2)}px`,
                        '--sway-duration': `${flake.swayDuration.toFixed(2)}s`,
                        animationDelay: `${flake.swayDelay.toFixed(2)}s`,
                    }}
                >
                    <span
                        className={`auth-snowfall__flake${flake.glow ? ' auth-snowfall__flake--glow' : ''}`}
                        style={{
                            width: `${flake.size.toFixed(2)}px`,
                            height: `${flake.size.toFixed(2)}px`,
                            opacity: flake.opacity.toFixed(2),
                            '--spin': `${flake.spin.toFixed(0)}deg`,
                            '--fall-duration': `${flake.fall.toFixed(2)}s`,
                            animationDelay: `${flake.fallDelay.toFixed(2)}s`,
                        }}
                    >
                        <SnowflakeGlyph />
                    </span>
                </span>
            ))}
        </div>
    );
}
