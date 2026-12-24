import { Loader2 } from 'lucide-react';

function MicrosoftLogo() {
    return (
        <svg
            aria-hidden="true"
            viewBox="0 0 21 21"
            className="h-[18px] w-[18px] shrink-0"
        >
            <rect x="1" y="1" width="9" height="9" fill="#f25022" />
            <rect x="11" y="1" width="9" height="9" fill="#7fba00" />
            <rect x="1" y="11" width="9" height="9" fill="#00a4ef" />
            <rect x="11" y="11" width="9" height="9" fill="#ffb900" />
        </svg>
    );
}

export default function MicrosoftSsoButton({ redirecting, onClick }) {
    return (
        <div>
            <button
                type="button"
                disabled={redirecting}
                onClick={onClick}
                className="inline-flex min-h-[44px] w-full items-center justify-center gap-2.5 rounded bg-[#f4f3f5] px-5 text-sm font-semibold text-[#102770] shadow-[0_8px_24px_rgba(244,243,245,0.16)] transition-colors hover:bg-[#ffeba7] hover:text-[#102770] focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#ffeba7] disabled:cursor-not-allowed disabled:opacity-70"
            >
                {redirecting ? (
                    <>
                        <Loader2
                            aria-hidden="true"
                            className="h-4 w-4 shrink-0 animate-spin motion-reduce:animate-none"
                        />
                        <span>Redirecting…</span>
                    </>
                ) : (
                    <>
                        <MicrosoftLogo />
                        <span>Sign in with Microsoft</span>
                    </>
                )}
            </button>
            <div className="my-2.5 flex items-center gap-3" aria-hidden="true">
                <span className="h-px flex-1 bg-[#c4c3ca]/25" />
                <span className="text-xs font-medium uppercase tracking-[0.14em] text-[#c4c3ca]">
                    or
                </span>
                <span className="h-px flex-1 bg-[#c4c3ca]/25" />
            </div>
        </div>
    );
}
