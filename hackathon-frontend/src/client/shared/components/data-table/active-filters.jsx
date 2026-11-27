import { X } from 'lucide-react';

import { Button } from '@/shared/components/ui/button';

/** Removable chips for the active f__<column> table filters. */
export default function ActiveFilters({ filters, columns, onRemove, onClearAll }) {
    const entries = Object.entries(filters ?? {});
    if (!entries.length) return null;

    return (
        <div className="flex flex-wrap items-center gap-1.5 text-xs" aria-label="Active column filters">
            <span className="text-muted-foreground">Filters:</span>
            {entries.map(([columnId, value]) => {
                const column = columns?.[columnId] ?? {};
                const label = column.label ?? columnId;
                const options = column.options ?? [];
                const display = String(value).split('|').filter(Boolean)
                    .map((part) => options.find((option) => option.value === part)?.label ?? part)
                    .join(', ');
                return (
                    <span
                        key={columnId}
                        className="inline-flex max-w-64 items-center gap-1 rounded-full border bg-muted/60 px-2 py-0.5"
                    >
                        <span className="font-medium">{label}:</span>
                        <span className="truncate" title={display}>{display}</span>
                        <button
                            type="button"
                            aria-label={`Remove ${label} filter`}
                            className="rounded-full p-0.5 hover:bg-accent"
                            onClick={() => onRemove?.(columnId)}
                        >
                            <X aria-hidden="true" className="size-3" />
                        </button>
                    </span>
                );
            })}
            <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs" onClick={() => onClearAll?.()}>
                Clear all
            </Button>
        </div>
    );
}
