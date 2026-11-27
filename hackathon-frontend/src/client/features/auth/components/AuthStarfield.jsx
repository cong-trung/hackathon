// Twinkling glints that sit exactly on the dots already painted into
// auth-space-bg.png. Positions/sizes are in that image's own 1600x900 space, and
// the layer below reproduces the same `background-size: cover;
// background-position: center` maths, so a glint lands on its dot at any window
// size instead of drifting. Regenerate the table if the artwork is ever swapped.
const ART_WIDTH = 1600;
const ART_HEIGHT = 900;

// [x, y, diameter (px in the artwork), brightness 0-1]
const ART_DOTS = [
    [368, 52, 7.0, 0.39],
    [1248, 80, 4.8, 0.58],
    [52, 93, 7.0, 0.87],
    [448, 119, 3.0, 0.38],
    [1072, 135, 7.0, 0.38],
    [692, 159, 3.6, 0.35],
    [480, 165, 6.0, 0.58],
    [1221, 170, 3.6, 0.35],
    [50, 198, 3.6, 0.35],
    [636, 203, 4.8, 0.55],
    [331, 235, 4.2, 0.39],
    [823, 245, 3.0, 0.87],
    [630, 258, 4.2, 1.0],
    [1357, 260, 7.0, 0.55],
    [1064, 263, 6.0, 1.0],
    [1510, 279, 6.0, 0.39],
    [876, 298, 2.4, 1.0],
    [449, 309, 4.2, 1.0],
    [198, 328, 3.6, 0.38],
    [1025, 330, 7.0, 0.87],
    [593, 359, 3.6, 0.87],
    [372, 363, 6.6, 0.45],
    [1229, 372, 3.6, 0.38],
    [707, 402, 2.0, 1.0],
    [1087, 442, 3.6, 0.35],
    [438, 464, 6.0, 0.35],
    [652, 465, 2.4, 0.58],
    [934, 490, 4.8, 0.55],
    [176, 505, 4.8, 0.55],
    [1170, 512, 6.6, 0.58],
    [80, 542, 4.2, 0.38],
    [690, 580, 2.4, 0.55],
    [808, 607, 4.2, 1.0],
    [446, 607, 5.4, 0.38],
    [656, 637, 2.4, 1.0],
    [1012, 649, 5.4, 0.45],
    [249, 666, 4.8, 0.35],
    [575, 685, 7.0, 0.39],
    [145, 688, 7.0, 0.45],
    [602, 704, 7.0, 0.87],
    [751, 721, 4.2, 0.58],
    [268, 733, 7.0, 0.58],
    [893, 750, 6.6, 0.55],
    [524, 812, 7.0, 1.0],
    [748, 822, 4.8, 0.45],
    [44, 845, 4.2, 0.35],
    [376, 857, 4.2, 0.87],
];

const percent = (value, total) => `${((value / total) * 100).toFixed(3)}%`;

export default function AuthStarfield() {
    return (
        <div aria-hidden="true" className="auth-starfield">
            <div className="auth-starfield__layer">
                {ART_DOTS.map(([x, y, diameter, brightness], index) => (
                    <span
                        key={`${x}-${y}`}
                        className="auth-starfield__dot"
                        style={{
                            left: percent(x, ART_WIDTH),
                            top: percent(y, ART_HEIGHT),
                            width: percent(diameter, ART_WIDTH),
                            '--star-brightness': String(brightness),
                            // Negative delays start every glint mid-cycle, so they never blink in unison.
                            animationDelay: `${(-((index * 0.53) % 3.4)).toFixed(2)}s`,
                            animationDuration: `${(2.4 + (index % 5) * 0.4).toFixed(2)}s`,
                        }}
                    />
                ))}
            </div>
        </div>
    );
}
