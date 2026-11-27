import { useEffect, useMemo, useState } from 'react';

const DEBOUNCE_MS = 300;

export default function useServerTable({ initialSort = 'created_at', initialDir = 'desc', tabKey } = {}) {
    const [search, setSearchInput] = useState('');
    const [q, setQ] = useState('');
    const [sort, setSortState] = useState(initialSort);
    const [dir, setDirState] = useState(initialDir);
    const [filters, setFiltersState] = useState({});
    const [activeFilters, setActiveFilters] = useState({});
    const [limit, setLimit] = useState(25);
    const [pagination, setPagination] = useState({ tabKey, offset: 0 });
    const offset = pagination.tabKey === tabKey ? pagination.offset : 0;
    const setOffset = (value) => setPagination({ tabKey, offset: value });

    useEffect(() => {
        const timer = setTimeout(() => setQ(search.trim()), DEBOUNCE_MS);
        return () => clearTimeout(timer);
    }, [search]);

    useEffect(() => {
        const timer = setTimeout(() => setActiveFilters(filters), DEBOUNCE_MS);
        return () => clearTimeout(timer);
    }, [filters]);

    const filterArgs = useMemo(() => Object.fromEntries(
        Object.entries(activeFilters).map(([key, value]) => [`f__${key}`, value]),
    ), [activeFilters]);

    function setSearch(value) { setSearchInput(value); setOffset(0); }

    function setFilter(key, value) {
        const text = String(value ?? '');
        setFiltersState((current) => {
            const next = { ...current };
            if (text.trim()) next[key] = text; else delete next[key];
            return next;
        });
        setOffset(0);
    }

    function clearFilters() { setFiltersState({}); setOffset(0); }

    function setSort(key, nextDir) {
        setSortState(key);
        setDirState(nextDir === 'desc' ? 'desc' : 'asc');
        setOffset(0);
    }

    function changeSort(key) {
        setSort(key, sort === key && dir === 'asc' ? 'desc' : 'asc');
    }

    function changeLimit(value) { setLimit(value); setOffset(0); }

    return {
        search, setSearch, sort, dir, limit, offset, filters,
        hasActiveFilters: Object.keys(filters).length > 0,
        setFilter, clearFilters, setSort, changeSort, changeLimit, setOffset,
        resetOffset: () => setOffset(0),
        args: { q, sort, dir, limit, offset, ...filterArgs },
    };
}
