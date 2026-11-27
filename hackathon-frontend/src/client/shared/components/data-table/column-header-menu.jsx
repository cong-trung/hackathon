import { useMemo, useState } from 'react';
import { ArrowDown, ArrowDownUp, ArrowUp, ListFilter, X } from 'lucide-react';

import {
    DropdownMenu,
    DropdownMenuCheckboxItem,
    DropdownMenuContent,
    DropdownMenuItem,
    DropdownMenuLabel,
    DropdownMenuSeparator,
    DropdownMenuTrigger,
} from '@/shared/components/ui/dropdown-menu';
import { Input } from '@/shared/components/ui/input';
import { cn } from '@/shared/lib/utils';

const CHOICE_TYPES = new Set(['choice', 'single']);
const SEARCH_THRESHOLD = 8;

/**
 * Standard column header menu: sort ascending/descending plus a per-column filter.
 * filter: { type: 'text' | 'number' | 'choice' | 'single', options?, placeholder?, label? }
 * - text/number: contains input (numbers also accept < / <= / > / >= / = operators server-side)
 * - choice: multi-select checkbox list joined with "|"
 * - single: one value at a time (checkbox list rendered as radio)
 */
export default function ColumnHeaderMenu({
    title,
    className,
    sortable = false,
    sorted = null,
    onSort,
    filter,
    filterValue = '',
    onFilterChange,
    iconOnly = false,
    align = 'start',
}) {
    const [optionSearch, setOptionSearch] = useState('');
    const options = filter?.options ?? [];
    const isChoice = CHOICE_TYPES.has(filter?.type);
    const selected = String(filterValue || '').split('|').filter(Boolean);
    const active = selected.length > 0 || (!isChoice && String(filterValue || '').trim() !== '');
    const visibleOptions = useMemo(() => {
        const needle = optionSearch.trim().toLowerCase();
        if (!needle) return options;
        return options.filter((option) => String(option.label).toLowerCase().includes(needle));
    }, [optionSearch, options]);

    if (!sortable && !filter) return title;

    function toggleChoice(value) {
        const next = selected.includes(value)
            ? selected.filter((entry) => entry !== value)
            : [...selected, value];
        onFilterChange?.(next.join('|'));
    }

    function toggleSingle(value) {
        onFilterChange?.(selected.includes(value) ? '' : value);
    }

    return (
        <DropdownMenu>
            <DropdownMenuTrigger asChild>
                <button
                    type="button"
                    aria-label={iconOnly ? `Filter ${title ?? ''}` : undefined}
                    className={cn(
                        'inline-flex min-w-0 items-center gap-1 rounded-sm text-left hover:opacity-90 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/80',
                        iconOnly ? 'w-auto p-0.5' : 'w-full',
                        className,
                    )}
                >
                    {!iconOnly && <span className="min-w-0 flex-1 truncate">{title}</span>}
                    {sortable && (sorted === 'asc'
                        ? <ArrowUp aria-hidden="true" className="size-3.5 shrink-0" />
                        : sorted === 'desc'
                            ? <ArrowDown aria-hidden="true" className="size-3.5 shrink-0" />
                            : <ArrowDownUp aria-hidden="true" className="size-3.5 shrink-0 opacity-60" />)}
                    {filter && (
                        <ListFilter
                            aria-hidden="true"
                            className={cn('size-3.5 shrink-0', active ? 'text-amber-300' : 'opacity-60')}
                        />
                    )}
                </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align={align} className="w-56">
                {sortable && (
                    <>
                        <DropdownMenuItem onSelect={() => onSort?.('asc')}>
                            <ArrowUp className="size-3.5 text-muted-foreground/70" />
                            Sort ascending
                            {sorted === 'asc' && (
                                <span className="ml-auto text-xs text-muted-foreground">Active</span>
                            )}
                        </DropdownMenuItem>
                        <DropdownMenuItem onSelect={() => onSort?.('desc')}>
                            <ArrowDown className="size-3.5 text-muted-foreground/70" />
                            Sort descending
                            {sorted === 'desc' && (
                                <span className="ml-auto text-xs text-muted-foreground">Active</span>
                            )}
                        </DropdownMenuItem>
                        {filter && <DropdownMenuSeparator />}
                    </>
                )}
                {filter && (
                    <>
                        <DropdownMenuLabel className="text-xs font-medium text-muted-foreground">
                            {filter.label ?? 'Filter'}
                        </DropdownMenuLabel>
                        {isChoice ? (
                            <>
                                {options.length > SEARCH_THRESHOLD && (
                                    <div className="px-2 pb-1">
                                        <Input
                                            value={optionSearch}
                                            onChange={(event) => setOptionSearch(event.target.value)}
                                            placeholder="Search values"
                                            className="h-8"
                                            onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
                                        />
                                    </div>
                                )}
                                <div className="max-h-52 overflow-y-auto">
                                    {visibleOptions.map((option) => (
                                        <DropdownMenuCheckboxItem
                                            key={option.value}
                                            checked={selected.includes(option.value)}
                                            onSelect={(event) => event.preventDefault()}
                                            onCheckedChange={() => (filter.type === 'single'
                                                ? toggleSingle(option.value)
                                                : toggleChoice(option.value))}
                                        >
                                            {option.label}
                                        </DropdownMenuCheckboxItem>
                                    ))}
                                    {!visibleOptions.length && (
                                        <p className="px-2 py-1.5 text-xs text-muted-foreground">No matching values</p>
                                    )}
                                </div>
                            </>
                        ) : (
                            <div className="px-2 pb-1">
                                <Input
                                    value={filterValue}
                                    placeholder={filter.placeholder ?? 'Contains...'}
                                    inputMode={filter.type === 'number' ? 'decimal' : undefined}
                                    onChange={(event) => onFilterChange?.(event.target.value)}
                                    className="h-8"
                                    onKeyDown={(event) => { if (event.key === 'Enter') event.preventDefault(); }}
                                />
                            </div>
                        )}
                        <DropdownMenuSeparator />
                        <DropdownMenuItem disabled={!active} onSelect={() => onFilterChange?.('')}>
                            <X className="size-3.5 text-muted-foreground/70" />
                            Clear filter
                        </DropdownMenuItem>
                    </>
                )}
            </DropdownMenuContent>
        </DropdownMenu>
    );
}
