import { useMemo, useRef, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { authErrorMessage, loginPath, useAuth } from '@/shared/hooks/useAuth';
import { useReactTable, getCoreRowModel, flexRender } from '@tanstack/react-table';
import { PencilIcon, PlusIcon, SearchIcon, Trash2 } from 'lucide-react';

import { useDeleteActionItemMutation, useGetActionItemOptionsQuery, useGetActionItemsMetaQuery, useGetActionItemsPageQuery } from '@/app/api/pypcsActionItemsApi';
import ActiveFilters from '@/shared/components/data-table/active-filters';
import ColumnHeaderMenu from '@/shared/components/data-table/column-header-menu';
import ServerPagination from '@/shared/components/data-table/ServerPagination';
import LazyTabs from '@/shared/components/lazy-tabs/LazyTabs';
import useServerTable from '@/shared/hooks/useServerTable';
import {
    AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
    AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/shared/components/ui/alert-dialog';
import { Badge } from '@/shared/components/ui/badge';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import IconTooltipButton from '@/shared/components/icon-tooltip-button';
import LinkifiedText from '@/shared/components/linkified-text';
import { Skeleton } from '@/shared/components/ui/skeleton';
import {
    Table,
    TableBody,
    TableCell,
    TableHead,
    TableHeader,
    TableRow,
} from '@/shared/components/ui/table';
import { scrollbarClassName } from '@/shared/utils/scrollbar';
import { columnWidth, tableWidth, vwColumnStyle } from '@/shared/utils/tableWidth';
import ActionItemForm from '../components/ActionItemForm';

const EMPTY = [];

const dateFilterOptions = [
    { label: 'Last 7 days', value: 'preset:7d' },
    { label: 'Last 30 days', value: 'preset:30d' },
    { label: 'Last 90 days', value: 'preset:90d' },
];

function toFilterOptions(values) {
    return (values ?? []).map((value) => ({ label: value, value }));
}

const applicability = [
    ['package', 'Package'],
    ['bare_die_lid', 'Bare die / Lid'],
    ['foveros', 'Foveros'],
    ['segment', 'Segment'],
    ['xvi_tool_type', 'xVI tool type'],
    ['lts_ball', 'LTS ball'],
    ['hdmx_ap_pan', 'HDMx AP Pan'],
];

// Clamp long values to the density-configured number of lines (--row-clamp).
const clampStyle = {
    display: '-webkit-box',
    WebkitBoxOrient: 'vertical',
    WebkitLineClamp: 'var(--row-clamp, 3)',
    overflow: 'hidden',
};

function TextCell({ value }) {
    const [expanded, setExpanded] = useState(false);
    const longText = String(value ?? '').length > 120;
    return (
        <div className="min-w-0 [overflow-wrap:anywhere]">
            <div className="whitespace-pre-line" style={longText && !expanded ? clampStyle : undefined}>
                {value ? <LinkifiedText text={value} /> : <span className="text-muted-foreground">-</span>}
            </div>
            {longText && <button type="button" aria-expanded={expanded}
                className="mt-1 text-primary underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                onClick={() => setExpanded(!expanded)}>
                {expanded ? 'Show less' : 'Show more'}
            </button>}
        </div>
    );
}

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

function badgeTint(value) {
    let hash = 0;
    for (const char of String(value)) hash = (hash * 31 + char.charCodeAt(0)) >>> 0;
    return BADGE_PALETTE[hash % BADGE_PALETTE.length];
}

function BadgesCell({ values, comment }) {
    return (
        <div className="flex w-full min-w-0 flex-wrap gap-1">
            {values?.length ? (
                values.map((value) => {
                    const neutral = NEUTRAL_BADGES.has(value);
                    return (
                        <Badge
                            key={value}
                            variant={neutral ? 'secondary' : 'outline'}
                            className={`max-w-full whitespace-normal text-left [overflow-wrap:anywhere] ${neutral ? '' : badgeTint(value)}`}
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

const frozen = {
    actions: 'sticky z-10 bg-table-frozen group-even:bg-table-frozen-stripe group-hover:bg-table-hover',
    nbr: 'sticky z-10 border-r-2 bg-table-frozen shadow-[2px_0_4px_-2px_rgba(0,0,0,0.15)] group-even:bg-table-frozen-stripe group-hover:bg-table-hover lg:border-r lg:shadow-none',
    event_id: 'lg:sticky lg:z-10 lg:bg-table-frozen lg:group-even:bg-table-frozen-stripe lg:group-hover:bg-table-hover',
    actionable_item: 'lg:sticky lg:z-10 lg:border-r-2 lg:bg-table-frozen lg:shadow-[2px_0_4px_-2px_rgba(0,0,0,0.15)] lg:group-even:bg-table-frozen-stripe lg:group-hover:bg-table-hover',
};

function TextValueCell({ getValue }) {
    return <TextCell value={getValue()} />;
}

function ApplicabilityValueCell({ row, getValue, column }) {
    return (
        <BadgesCell
            values={getValue()}
            comment={column.id === 'xvi_tool_type' ? row.original.xvi_tool_comment : ''}
        />
    );
}

function UpdatedAtCell({ getValue }) {
    return (
        <span className="whitespace-nowrap text-muted-foreground">
            {getValue() ? new Date(getValue()).toLocaleString() : '-'}
        </span>
    );
}

function ActionCell({ row, table }) {
    if (!table.options.meta.canEdit) return null;
    return (
        <div className="flex flex-wrap items-center gap-1">
            <IconTooltipButton
                type="button"
                label={`Edit item NBr# ${row.original.nbr}`}
                icon={PencilIcon}
                className="size-7"
                onClick={() => table.options.meta.onEdit(row.original)}
            />
            {table.options.meta.canDelete && (
                <IconTooltipButton
                    type="button"
                    label={`Delete item NBr# ${row.original.nbr}`}
                    icon={Trash2}
                    className="size-7 text-destructive hover:text-destructive"
                    onClick={() => table.options.meta.onDelete(row.original)}
                />
            )}
        </div>
    );
}

function DefaultCell({ getValue }) {
    const value = getValue();
    return typeof value === 'string' ? <LinkifiedText text={value} /> : value;
}

function columnsFor(showHdmxApPan, fieldOptions = {}) {
    const text = (key, title, size = 105, minPx) => ({
        accessorKey: key,
        header: title,
        size,
        cell: TextValueCell,
        meta: { sortable: true, minPx, filter: { type: 'text', placeholder: 'Contains...' } },
    });

    return [
        {
            id: 'actions',
            header: <span className="sr-only">Actions</span>,
            size: 38,
            cell: ActionCell,
            meta: { minPx: 68 },
        },
        {
            accessorKey: 'nbr',
            header: 'NBr#',
            size: 35,
            meta: { sortable: true, minPx: 64, filter: { type: 'text', placeholder: 'Contains...' } },
        },
        text('event_id', 'Event ID', 62, 80),
        text('actionable_item', 'Actionable item', 105, 140),
        {
            accessorKey: 'module',
            header: 'Module',
            size: 90,
            cell: ApplicabilityValueCell,
            meta: { filter: { type: 'choice', options: toFilterOptions(fieldOptions.module) } },
        },
        text('reference', 'Reference', 120),
        text('description', 'Description', 125),
        ...applicability.filter(([key]) => key !== 'hdmx_ap_pan' || showHdmxApPan).map(([key, title]) => ({
            accessorKey: key,
            header: title,
            size: 85,
            cell: ApplicabilityValueCell,
            meta: {
                filter: {
                    type: 'choice',
                    options: toFilterOptions(fieldOptions[key]),
                },
            },
        })),
        text('update_by', 'Update by', 75),
        text('scenario', 'Scenario', 120),
        {
            accessorKey: 'updated_at',
            header: 'Updated at',
            size: 90,
            cell: UpdatedAtCell,
            meta: {
                sortable: true,
                filter: { type: 'single', label: 'Updated date', options: dateFilterOptions },
            },
        },
    ];
}

export default function ActionableItemsPage() {
    const { isAuthenticated, permissions, isAdmin } = useAuth();
    const canEdit = Boolean(permissions.can_edit_action_items);
    const location = useLocation();
    const [searchParams] = useSearchParams();
    const metaQuery = useGetActionItemsMetaQuery();
    const optionsQuery = useGetActionItemOptionsQuery();
    const tabs = metaQuery.data?.tabs ?? EMPTY;
    const requestedModule = searchParams.get('module');
    const selectedModule = tabs.some((tab) => tab.key === requestedModule)
        ? requestedModule : tabs.find((tab) => tab.count > 0)?.key ?? tabs[0]?.key ?? '';
    const tableState = useServerTable({ tabKey: selectedModule, initialSort: 'nbr', initialDir: 'asc' });
    const { currentData: data, isLoading, isFetching, isError, refetch } = useGetActionItemsPageQuery(
        { module: selectedModule, ...tableState.args }, { skip: !selectedModule },
    );
    const loadingPage = isLoading || (isFetching && !data);
    const [deleteActionItem, { isLoading: isDeleting }] = useDeleteActionItemMutation();
    const searchRef = useRef(null);
    const deletedRef = useRef(false);
    const [activeItem, setActiveItem] = useState(undefined);
    const [pendingDelete, setPendingDelete] = useState(null);
    const [deleteError, setDeleteError] = useState('');
    const visibleItems = data?.items ?? EMPTY;
    const fieldOptions = optionsQuery.data?.fields ?? {};
    const columns = useMemo(
        () => columnsFor(selectedModule.toLowerCase() === 'hdmx', fieldOptions),
        [selectedModule, fieldOptions],
    );
    const filterColumns = useMemo(() => {
        const descriptors = {};
        for (const column of columns) {
            if (column.accessorKey && column.meta?.filter) {
                descriptors[column.accessorKey] = {
                    label: column.header,
                    options: column.meta.filter.options,
                };
            }
        }
        return descriptors;
    }, [columns]);
    const table = useReactTable({
        data: visibleItems,
        columns,
        defaultColumn: { minSize: 0 },
        meta: {
            onEdit: (item) => { if (canEdit) setActiveItem(item); },
            canEdit,
            onDelete: (item) => { deletedRef.current = false; setDeleteError(''); setPendingDelete(item); },
            canDelete: isAdmin,
        },
        getRowId: (row) => String(row.nbr),
        getCoreRowModel: getCoreRowModel(),
    });
    const rowModel = table.getRowModel();
    const leafColumns = table.getAllLeafColumns();
    const applicabilityStart = leafColumns.findIndex((column) => column.id === applicability[0][0]);
    const applicabilityEnd =
        leafColumns.reduce(
            (end, column, index) => (
                applicability.some(([key]) => key === column.id) ? index + 1 : end
            ),
            applicabilityStart,
        );

    async function confirmDelete() {
        if (!pendingDelete || isDeleting) return;
        setDeleteError('');
        try {
            await deleteActionItem({ nbr: pendingDelete.nbr, expectedVersion: pendingDelete.version }).unwrap();
            if (visibleItems.length === 1 && tableState.offset > 0) {
                tableState.setOffset(Math.max(0, tableState.offset - tableState.limit));
            }
            deletedRef.current = true;
            setPendingDelete(null);
        } catch (error) {
            setDeleteError(error?.status === 409
                ? error.data?.detail?.message ?? 'This item changed. Reload the page and try again.'
                : error?.status === 401 || error?.status === 403
                  ? authErrorMessage(error)
                  : error?.status === 404
                    ? 'This action item no longer exists.'
                    : 'Could not delete the action item. Please try again.');
        }
    }

    function renderHeader(column) {
        const meta = column.columnDef.meta ?? {};
        if (!meta.sortable && !meta.filter) return column.columnDef.header;
        return (
            <ColumnHeaderMenu
                title={column.columnDef.header}
                sortable={Boolean(meta.sortable)}
                sorted={tableState.sort === column.id ? tableState.dir : null}
                onSort={(direction) => tableState.setSort(column.id, direction)}
                filter={meta.filter}
                filterValue={tableState.filters[column.id] ?? ''}
                onFilterChange={(value) => tableState.setFilter(column.id, value)}
            />
        );
    }

    return (
        <div className="flex min-w-0 flex-col gap-3 md:h-full md:min-h-0 md:overflow-hidden">
            <h1 className="sr-only">Actionable Items</h1>
            {metaQuery.isError && <div role="alert">Could not load modules. <Button variant="outline" onClick={metaQuery.refetch}>Retry</Button></div>}
            <LazyTabs tabs={tabs} activeKey={selectedModule} urlParam="module" loading={!metaQuery.data}
                onChange={() => tableState.resetOffset()} renderPanel={() => (<>
            <div className="flex flex-wrap items-center gap-3">
                {!isAuthenticated && <Link className="text-sm underline" to={loginPath(location.pathname + location.search)}>Log in to edit</Link>}
                <div className="ml-auto flex flex-wrap items-center gap-2">
                    <div className="relative w-full md:w-64">
                        <SearchIcon className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                        <Input
                            ref={searchRef}
                            type="search"
                            aria-label="Search action items"
                            placeholder="Search action items"
                            value={tableState.search}
                            onChange={(event) => tableState.setSearch(event.target.value)}
                            className="pl-9"
                        />
                    </div>
                    {canEdit && <IconTooltipButton label="Add new item" icon={PlusIcon} variant="default" onClick={() => setActiveItem(null)} />}
                </div>
                <span className="sr-only" role="status" aria-live="polite">{data?.total ?? 0} action items found</span>
            </div>

            <ActiveFilters
                filters={tableState.filters}
                columns={filterColumns}
                onRemove={(columnId) => tableState.setFilter(columnId, '')}
                onClearAll={tableState.clearFilters}
            />

            {isError ? (
                <div role="alert" className="rounded-md border border-destructive/30 p-5 text-sm text-destructive">
                    Could not load action items.{' '}
                    <Button type="button" variant="outline" onClick={refetch}>
                        Retry
                    </Button>
                </div>
            ) : loadingPage ? (
                <div aria-label="Loading action items" className="space-y-3 rounded-md border p-4">
                    <Skeleton className="h-10 w-full" />
                    {[1, 2, 3, 4].map((row) => (
                        <Skeleton key={row} className="h-16 w-full" />
                    ))}
                </div>
            ) : (
                <div className={`min-h-[320px] min-w-0 max-w-full overflow-auto rounded-md border border-table-border md:min-h-0 md:flex-1 ${scrollbarClassName}`}>
                    <Table style={{ width: tableWidth(leafColumns) }} className="table-fixed border-separate border-spacing-0 text-sm">
                        <colgroup>
                            {leafColumns.map((column) => (
                                                    <col key={column.id} style={{ width: columnWidth(column) }} />
                            ))}
                        </colgroup>
                        <TableHeader className="sticky top-0 z-20 bg-table-header text-table-header-foreground">
                            <TableRow className="h-10 border-b bg-table-header hover:bg-table-header">
                                {leafColumns.slice(0, applicabilityStart).map((column) => (
                                    <TableHead
                                        key={column.id}
                                        rowSpan={2}
                                        aria-sort={column.columnDef.meta?.sortable ? (tableState.sort === column.id ? (tableState.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined}
                                        style={vwColumnStyle(column, Boolean(frozen[column.id]), leafColumns)}
                                        className={`border-b border-r border-white/20 align-middle font-semibold text-table-header-foreground ${frozen[column.id] || ''} ${frozen[column.id] ? '!z-30 !bg-table-header' : ''}`}
                                    >
                                        {renderHeader(column)}
                                    </TableHead>
                                ))}
                                <TableHead colSpan={applicabilityEnd - applicabilityStart} className="border-b border-r border-table-border bg-table-subheader text-center font-semibold text-table-subheader-foreground">
                                    Applicability (Product Info questions)
                                </TableHead>
                                {leafColumns.slice(applicabilityEnd).map((column) => (
                                    <TableHead key={column.id} rowSpan={2} aria-sort={column.columnDef.meta?.sortable ? (tableState.sort === column.id ? (tableState.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined} style={vwColumnStyle(column, false, leafColumns)} className="border-b border-r border-white/20 align-middle font-semibold text-table-header-foreground">
                                        {renderHeader(column)}
                                    </TableHead>
                                ))}
                            </TableRow>
                            <TableRow className="h-10 border-b bg-table-header hover:bg-table-header">
                                {leafColumns.slice(applicabilityStart, applicabilityEnd).map((column) => (
                                    <TableHead key={column.id} aria-sort={column.columnDef.meta?.sortable ? (tableState.sort === column.id ? (tableState.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined} style={vwColumnStyle(column, false, leafColumns)} className="border-b border-r border-white/20 font-semibold text-table-header-foreground">
                                        {renderHeader(column)}
                                    </TableHead>
                                ))}
                            </TableRow>
                        </TableHeader>
                        <TableBody>
                            {rowModel.rows.length ? (
                                rowModel.rows.map((row) => (
                                    <TableRow key={row.id} className="group even:bg-table-stripe hover:bg-table-hover">
                                        {row.getVisibleCells().map((cell) => (
                                            <TableCell
                                                key={cell.id}
                                                style={vwColumnStyle(cell.column, Boolean(frozen[cell.column.id]), leafColumns)}
                                                className={`border-b border-r border-table-border py-[var(--table-cell-pad-y)] align-top [overflow-wrap:anywhere] ${cell.column.id === 'actions' ? 'px-1' : ''} ${frozen[cell.column.id] || ''}`}
                                            >
                                                {flexRender(cell.column.columnDef.cell ?? DefaultCell, cell.getContext())}
                                            </TableCell>
                                        ))}
                                    </TableRow>
                                ))
                            ) : (
                                <TableRow>
                                    <TableCell colSpan={leafColumns.length} className="h-32 text-center text-muted-foreground">
                                        {tableState.args.q || tableState.hasActiveFilters ? <>No matching actionable items in {selectedModule}.{' '}
                                            <Button type="button" variant="outline" size="sm" onClick={() => { tableState.setSearch(''); tableState.clearFilters(); }}>Clear filters</Button>
                                        </> : selectedModule ? `No actionable items tagged for ${selectedModule}.` : 'No actionable items yet.'}
                                    </TableCell>
                                </TableRow>
                            )}
                        </TableBody>
                    </Table>
                </div>
            )}

            {!loadingPage && !isError && <ServerPagination label="Action items" total={data?.total ?? 0}
                limit={tableState.limit} offset={tableState.offset} onOffsetChange={tableState.setOffset} onLimitChange={tableState.changeLimit} />}
            </>)} />

            {canEdit && activeItem !== undefined && (
                <ActionItemForm
                    key={activeItem?.nbr ?? 'new'}
                    item={activeItem}
                    onReload={async () => {
                        const latest = await refetch().unwrap();
                        const item = latest.items.find((entry) => entry.nbr === activeItem.nbr);
                        if (!item) throw new Error('Action item is no longer on this page.');
                        return item;
                    }}
                    onClose={() => setActiveItem(undefined)}
                />
            )}
            <AlertDialog open={Boolean(pendingDelete)} onOpenChange={(open) => { if (!open && !isDeleting) setPendingDelete(null); }}>
                <AlertDialogContent onCloseAutoFocus={(event) => {
                    if (deletedRef.current) {
                        event.preventDefault();
                        searchRef.current?.focus();
                        deletedRef.current = false;
                    }
                }}>
                    <AlertDialogHeader>
                        <AlertDialogTitle>Delete item NBr# {pendingDelete?.nbr}?</AlertDialogTitle>
                        <AlertDialogDescription>This action cannot be undone.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                        {deleteError && <p role="alert" className="mr-auto text-sm text-destructive">{deleteError}</p>}
                        <AlertDialogCancel disabled={isDeleting}>Cancel</AlertDialogCancel>
                        <AlertDialogAction disabled={isDeleting} className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
                            onClick={(event) => { event.preventDefault(); confirmDelete(); }}>
                            {isDeleting ? 'Deleting...' : 'Delete'}
                        </AlertDialogAction>
                    </AlertDialogFooter>
                </AlertDialogContent>
            </AlertDialog>
        </div>
    );
}
