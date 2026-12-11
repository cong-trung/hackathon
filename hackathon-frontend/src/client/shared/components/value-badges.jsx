/* eslint-disable react-refresh/only-export-components -- helpers intentionally live beside the component */
import { Badge } from '@/shared/components/ui/badge';
import LinkifiedText from '@/shared/components/linkified-text';
import { cn } from '@/shared/lib/utils';

// Soft tints for badge values. Light text shade by default; the app's dark themes
// (midnight, intel-dark) set the `dark` class on <html>, so `dark:` switches to a light shade.
const BADGE_PALETTE = [
    'border-sky-500/30 bg-sky-500/10 text-sky-900 dark:text-sky-100',
    'border-emerald-500/30 bg-emerald-500/10 text-emerald-900 dark:text-emerald-100',
    'border-amber-500/30 bg-amber-500/10 text-amber-900 dark:text-amber-100',
    'border-violet-500/30 bg-violet-500/10 text-violet-900 dark:text-violet-100',
    'border-rose-500/30 bg-rose-500/10 text-rose-900 dark:text-rose-100',
    'border-teal-500/30 bg-teal-500/10 text-teal-900 dark:text-teal-100',
];
const NEUTRAL_BADGES = new Set(['All', 'NA', 'Multiple']);

export function badgeTint(value) {
    let hash = 0;
    for (const char of String(value)) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    return BADGE_PALETTE[hash % BADGE_PALETTE.length];
}

export function ValueBadges({ values, comment, className }) {
    return (
        <div className={cn('flex w-full min-w-0 flex-wrap gap-1', className)}>
            {values?.length ? (
                values.map((value) => {
                    const neutral = NEUTRAL_BADGES.has(value);
                    return (
                        <Badge
                            key={value}
                            variant={neutral ? 'secondary' : 'outline'}
                            className={cn(
                                'max-w-full whitespace-normal text-left [overflow-wrap:break-word]',
                                !neutral && badgeTint(value),
                            )}
                        >
                            {value}
                        </Badge>
                    );
                })
            ) : (
                <span className="text-muted-foreground">-</span>
            )}
            {values?.includes('Multiple') && comment && (
                <span className="w-full whitespace-pre-line break-words text-xs text-muted-foreground">
                    <LinkifiedText text={comment} />
                </span>
            )}
        </div>
    );
}

export default ValueBadges;
