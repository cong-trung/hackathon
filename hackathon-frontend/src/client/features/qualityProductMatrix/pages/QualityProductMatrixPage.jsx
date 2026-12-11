import { useCallback, useEffect, useMemo, useState } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import { toast } from 'sonner';
import { loginPath, useAuth } from '@/shared/hooks/useAuth';
import { flexRender, getCoreRowModel, useReactTable } from '@tanstack/react-table';
import { DownloadIcon, Info, Paperclip, PencilIcon, SearchIcon } from 'lucide-react';

import { useGetProductActionMatrixMetaQuery, useGetProductActionMatrixPageQuery, useGetProductActionMatrixRowQuery } from '@/app/api/productActionMatrixApi';
import ActiveFilters from '@/shared/components/data-table/active-filters';
import ColumnHeaderMenu from '@/shared/components/data-table/column-header-menu';
import ServerPagination from '@/shared/components/data-table/ServerPagination';
import LazyTabs from '@/shared/components/lazy-tabs/LazyTabs';
import useServerTable from '@/shared/hooks/useServerTable';
import { Badge } from '@/shared/components/ui/badge';
import { Button } from '@/shared/components/ui/button';
import IconTooltipButton from '@/shared/components/icon-tooltip-button';
import LinkifiedText, { hasUrl, stripUrls } from '@/shared/components/linkified-text';
import ValueBadges, { badgeTint } from '@/shared/components/value-badges';
import { Checkbox } from '@/shared/components/ui/checkbox';
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from '@/shared/components/ui/dialog';
import { Input } from '@/shared/components/ui/input';
import { Popover, PopoverContent, PopoverTrigger } from '@/shared/components/ui/popover';
import { Skeleton } from '@/shared/components/ui/skeleton';
import {
    Table, TableBody, TableCell, TableHead, TableHeader, TableRow,
} from '@/shared/components/ui/table';
import { Tooltip, TooltipContent, TooltipProvider, TooltipTrigger } from '@/shared/components/ui/tooltip';
import { scrollbarClassName } from '@/shared/utils/scrollbar';
import { columnWidth, tableWidth, vwColumnStyle } from '@/shared/utils/tableWidth';
import RowEditor from '../components/RowEditor';
import { mergeMatrixTabs } from '../tabs.config';

const EMPTY = [];
const attributes = [
    ['product_name', 'Product', 85],
    ['module_group', 'Module', 55],
    ['package', 'Package', 55],
    ['bare_die_lid', 'Bare die / Lid', 45],
    ['segment', 'Segment', 50],
    ['fab_technology', 'Fab Technology', 60],
];
const sortableColumns = ['product_name', 'module_group'];
const stickyColumns = new Set(['product_name', 'module_group']);
// Sizes are tenths of vw: metadata totals 40vw (400 incl. completion 50), actions 7vw each.
const COMPLETION_SIZE = 50;
const ACTION_SIZE = 70;
// Pixel floors (meta.minPx) so narrow viewports do not squeeze header titles or content.
const ATTRIBUTE_MIN_PX = {
    product_name: 160,
    module_group: 90,
    package: 96,
    bare_die_lid: 100,
    segment: 100,
    fab_technology: 124,
};
const COMPLETION_MIN_PX = 84;
const ACTION_MIN_PX = 72;
const statusFilterOptions = [
    { label: 'Yes', value: 'Yes' },
    { label: 'Pending (CP)', value: 'Pending' },
    { label: 'No Go with approval', value: 'NoGo' },
    { label: 'NA', value: 'NA' },
];

function stickyClass(column, header = false) {
    if (!stickyColumns.has(column.id)) return '';
    const edge = column.id === 'module_group'
        ? 'border-r-2 shadow-[2px_0_4px_-2px_rgba(0,0,0,0.15)]' : '';
    return `sticky ${header ? 'z-30 bg-table-header' : 'z-10 bg-table-frozen group-even:bg-table-frozen-stripe group-hover:bg-table-hover'} ${edge}`;
}

function normalizeSpaces(text) {
    return String(text ?? '').replace(/\u00A0/g, ' ');
}

function splitPipeValues(value) {
    if (!value) return EMPTY;
    return Array.from(new Set(
        String(value)
            .split('|')
            .map((entry) => entry.trim())
            .filter(Boolean),
    ));
}

function applicableActions(row, actions) {
    return actions.filter((action) => action.modules?.some((module) =>
        module.toLowerCase() === row.module_group?.toLowerCase()));
}

function formatRate(pct) {
    return pct == null ? '—' : `${pct}%`;
}

function rateColor(pct) {
    if (pct == null) return 'text-muted-foreground';
    return pct >= 100 ? 'text-status-success-foreground' : 'text-status-warning-foreground';
}

function CompletionCell({ row }) {
    const completion = row.original.completion;
    if (completion?.pct == null) {
        return <span className="text-muted-foreground">—</span>;
    }
    const color = completion.pct >= 100
        ? 'border-status-success-foreground bg-status-success text-status-success-foreground'
        : 'border-status-warning-foreground bg-status-warning text-status-warning-foreground';
    const pending = Math.max(completion.applicable - completion.decided, 0);
    const breakdown = `${completion.yes} Yes · ${completion.decided - completion.yes} No Go · ${pending} Pending · ${completion.na} NA`;
    return (
        <Badge variant="outline" className={`whitespace-nowrap px-1.5 py-0.5 text-[0.6875rem] ${color}`}
            title={`Completion ${completion.pct}% (${breakdown})`}
            aria-label={`${row.original.product_name}: ${completion.pct}% complete (${breakdown})`}>
            {completion.pct}%
        </Badge>
    );
}

// One token per action column: Proliferation = Yes / (products the action applies to - NA).
function ActionProliferation({ stats }) {
    if (!stats) return null;
    const pct = stats.proliferation_pct;
    const pending = Math.max(stats.applicable - stats.decided, 0);
    const breakdown = `${stats.yes} Yes \u00b7 ${stats.decided - stats.yes} No Go \u00b7 ${pending} Pending \u00b7 ${stats.na} NA`;
    const formula = `Yes / (products - NA) = ${stats.yes} / (${stats.checked} - ${stats.na})`;
    const color = pct != null && pct >= 100
        ? 'border-status-success-foreground bg-status-success text-status-success-foreground'
        : 'border-status-warning-foreground bg-status-warning text-status-warning-foreground';
    return (
        <Badge variant="outline"
            className={`whitespace-nowrap px-1 py-0 text-[0.625rem] font-semibold ${pct == null ? 'text-muted-foreground' : color}`}
            title={`Proliferation ${pct == null ? 'n/a' : `${pct}%`} - ${formula} (${breakdown})`}
            aria-label={`Proliferation ${pct == null ? 'not applicable' : `${pct} percent`}: ${stats.yes} of ${stats.applicable} applicable products. ${breakdown}`}>
            {pct == null ? '\u2014' : `${pct}%`}
            {stats.applicable ? <span className="ml-1 font-normal opacity-80">{stats.yes}/{stats.applicable}</span> : null}
        </Badge>
    );
}

function cleanText(value) {
    return String(value ?? '')
        .replace(/\s+/g, ' ')
        .replace(/\(\s+/g, '(')
        .replace(/\s+\)/g, ')')
        .trim();
}

function sameText(a, b) {
    const clean = (value) => String(value ?? '').toLowerCase().replace(/[^a-z0-9]/g, '');
    return clean(a) === clean(b);
}

function ProductCell({ row, table }) {
    const productName = cleanText(row.original.product_name) || 'Unnamed product';
    const isDraft = row.original.submission_status === 'draft';
    const showEdit = table.options.meta.canEdit
        && row.original.can_edit
        && applicableActions(row.original, table.options.meta.actions).length > 0;
    const prodgroupValues = splitPipeValues(row.original.prodgroup3)
        .map(cleanText)
        .filter(Boolean);
    const showProdgroup = prodgroupValues.length > 0
        && !prodgroupValues.every((value) => sameText(value, row.original.product_name));
    const showMetaLine = showProdgroup || isDraft || showEdit;
    return (
        <div className="min-w-0">
            <div className="font-semibold [overflow-wrap:break-word]">
                {productName}
            </div>
            {showMetaLine && (
                <div className="mt-0.5 flex flex-wrap items-center gap-1">
                    {showProdgroup && (
                        <span className="min-w-0 text-[0.6875rem] text-muted-foreground [overflow-wrap:break-word]">
                            <span className="sr-only">ProdGroup3: </span>{prodgroupValues.join(', ')}
                        </span>
                    )}
                    {isDraft && (
                        <Badge
                            variant="outline"
                            className="shrink-0 px-1 py-0 text-[0.625rem] leading-4"
                        >
                            Draft
                        </Badge>
                    )}
                    {showEdit && (
                        <IconTooltipButton
                            label={`Edit ${productName} ${row.original.module_group}`}
                            icon={PencilIcon}
                            type="button"
                            className="ml-auto size-6 shrink-0 [&_svg]:size-3.5"
                            onClick={() => table.options.meta.onEdit(row.original, null)}
                        />
                    )}
                </div>
            )}
        </div>
    );
}

function ModuleCell({ row }) {
    const module = row.original.module_group;
    if (!module) return <span className="text-muted-foreground">-</span>;
    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <span
                    tabIndex={0}
                    className="inline-flex max-w-full cursor-help rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                >
                    <Badge
                        variant="outline"
                        className={`max-w-full whitespace-normal text-left [overflow-wrap:break-word] ${badgeTint(module)}`}
                    >
                        {module}
                    </Badge>
                </span>
            </TooltipTrigger>
            <TooltipContent className="max-w-xs whitespace-pre-line break-words">
                Module keys: {row.original.module_keys?.join(', ') || '—'}{'\n'}
                Operations: {row.original.operations?.join(', ') || '—'}
            </TooltipContent>
        </Tooltip>
    );
}

function AttributeCell({ getValue }) {
    return <ValueBadges values={splitPipeValues(getValue())} />;
}

const STATUS_LABELS = {
    Yes: 'Yes',
    Pending: 'Pending',
    NoGo: 'No Go',
    NA: 'NA',
};
const STATUS_STYLES = {
    Yes: 'bg-green-700 text-white',
    Pending: 'bg-red-600 text-white',
    NoGo: 'bg-sky-500 text-white',
    NA: 'bg-muted text-foreground',
};
const STATUS_DRAFT_STYLES = {
    Yes: 'bg-status-success text-status-success-foreground',
    Pending: 'bg-destructive/20 text-destructive',
    NoGo: 'bg-status-info text-status-info-foreground',
    NA: 'bg-muted text-foreground',
};
const STATUS_HOVER_STYLES = {
    Yes: 'hover:bg-green-800',
    Pending: 'hover:bg-red-700',
    NoGo: 'hover:bg-sky-600',
    NA: 'hover:bg-accent',
};

const normalizeText = (value) => String(value || '')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim()
    .replace(/[\s.…,;:!?-]+$/u, '');

// The description frequently repeats the actionable item; treat it as a duplicate
// when it is empty, identical, or one text is a prefix of the other.
function isDuplicateDetail(title, detail) {
    const a = normalizeText(title);
    const b = normalizeText(detail);
    return !b || a === b || (Boolean(a) && (a.startsWith(b) || b.startsWith(a)));
}

function StatusCell({ row, column, table }) {
    const action = column.columnDef.meta.action;
    if (!applicableActions(row.original, [action]).length) {
        return <span className="block p-2 text-muted-foreground"><span aria-hidden="true">—</span><span className="sr-only">Not applicable to {row.original.module_group}</span></span>;
    }
    const cell = row.original.cells?.[action.nbr];
    const rawStatus = cell?.status;
    const status = rawStatus || 'Pending';
    const label = STATUS_LABELS[status] ?? status;
    const draft = cell?.decision_state === 'draft';
    // The backend check layer fills NA for actions the product type rules out; those carry
    // not_applicable and no author yet, so they are flagged rather than looking hand-decided.
    const autoNa = Boolean(cell?.not_applicable) && !cell?.updated_by;
    const editable = table.options.meta.canEdit && row.original.can_edit;
    // Auto NA and manual NA share one look; the "auto" second line tells them apart.
    const naStyle = `${STATUS_STYLES.NA} border border-border`;
    const style = autoNa
        ? naStyle
        : draft
            ? `${STATUS_DRAFT_STYLES[status] ?? 'bg-muted text-muted-foreground'} border border-dashed border-border`
            : status === 'NA' ? naStyle : STATUS_STYLES[status] ?? 'text-muted-foreground';
    const hover = autoNa ? STATUS_HOVER_STYLES.NA : STATUS_HOVER_STYLES[status] ?? 'hover:bg-muted';
    const cleanComment = stripUrls(cell?.comment || '');
    const comment = `${cleanComment}${cell?.comment_truncated ? '…' : ''}`;
    const secondary = autoNa ? 'auto' : cleanComment ? comment : '';
    const evidence = cell?.evidence ?? [];
    const description = autoNa
        ? 'NA applied automatically - this action does not apply to the product type. Open the row to see the reason.'
        : draft
        ? `Draft · ${label} · ${comment || '—'} · ${cell.updated_by || '—'} · ${cell.updated_at || '—'}`
        : rawStatus || comment || evidence.length || cell.updated_by
            ? `${comment}${evidence.length ? `\nEvidence: ${evidence.join(', ')}` : ''}${cell.updated_by ? `\nUpdated by: ${cell.updated_by}` : ''}${cell.updated_at ? `\nUpdated at: ${cell.updated_at}` : ''}`
            : '';

    const content = draft ? <span className="flex items-center gap-1 truncate">
        <span className="truncate">{label}</span><span className="shrink-0 text-[0.5625rem]">draft</span>
        {evidence.length > 0 && <Paperclip aria-hidden="true" className="size-3 shrink-0" />}
    </span> : <>
        <span className="flex min-w-0 items-center gap-1">
            <span className="min-w-0 truncate font-medium">{label}</span>
            {evidence.length > 0 && <Paperclip aria-hidden="true" className="size-3 shrink-0" />}
        </span>
        {secondary && <span className="min-w-0 truncate text-[0.625rem] leading-tight opacity-80">{secondary}</span>}
    </>;
    if (!editable) return <span className={`flex h-10 w-full min-w-0 flex-col justify-center overflow-hidden rounded-sm px-2 text-left text-xs ${style}`}
        aria-label={`${row.original.product_name} ${action.event_id || `#${action.nbr}`}: ${label}`}
        title={description || undefined}>{content}</span>;

    return (
        <Tooltip>
            <TooltipTrigger asChild>
                <button type="button" className={`flex h-10 w-full min-w-0 flex-col justify-center overflow-hidden rounded-sm px-2 text-left text-xs focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring ${style} ${hover}`}
                    aria-label={`${row.original.product_name} ${action.event_id || `#${action.nbr}`}: ${label}`}
                    onClick={() => table.options.meta.onEdit(row.original, action.nbr)}>{content}</button>
            </TooltipTrigger>
            {description && <TooltipContent className="max-w-xs whitespace-pre-line break-words">{description}</TooltipContent>}
        </Tooltip>
    );
}

function columnsFor(actions, moduleOptions) {
    return [
        ...attributes.map(([key, title, size]) => ({
            accessorKey: key,
            header: title,
            size,
            cell: key === 'product_name' ? ProductCell : key === 'module_group' ? ModuleCell : AttributeCell,
            meta: {
                sortable: sortableColumns.includes(key),
                minPx: ATTRIBUTE_MIN_PX[key],
                filter: key === 'module_group'
                    ? { type: 'single', options: moduleOptions }
                    : { type: 'text', placeholder: 'Contains...' },
            },
        })),
        {
            id: 'completion',
            header: '% Done',
            size: COMPLETION_SIZE,
            cell: CompletionCell,
            meta: { sortable: true, minPx: COMPLETION_MIN_PX, filter: { type: 'number', placeholder: 'e.g. <100 or =100' } },
        },
        ...actions.map((action) => ({
            id: `action-${action.nbr}`,
            header: normalizeSpaces(stripUrls(action.actionable_item)) || '—',
            size: ACTION_SIZE,
            meta: { action, minPx: ACTION_MIN_PX, filter: { type: 'choice', options: statusFilterOptions } },
            cell: StatusCell,
        })),
    ];
}

export default function QualityProductMatrixPage() {
    const { isAuthenticated, isViewer } = useAuth();
    const canEdit = isAuthenticated && !isViewer;
    const location = useLocation();
    const [searchParams, setSearchParams] = useSearchParams();
    const tableState = useServerTable({ initialSort: 'product_name', initialDir: 'asc', tabKey: searchParams.get('module') });
    const [needsReview, setNeedsReview] = useState(false);
    const [editor, setEditor] = useState(null);
    const [activeDescription, setActiveDescription] = useState(null);
    const metaQuery = useGetProductActionMatrixMetaQuery();
    const tabs = useMemo(() => mergeMatrixTabs(metaQuery.currentData), [metaQuery.currentData]);
    const requestedModule = searchParams.get('module');
    const activeKey = tabs.some((tab) => tab.key === requestedModule) ? requestedModule : '__all__';
    const moduleGroup = activeKey === '__all__' ? '' : activeKey;
    const query = useGetProductActionMatrixPageQuery({
        module_group: moduleGroup, ...tableState.args, needs_review: needsReview,
    }, { skip: !metaQuery.currentData || metaQuery.isError });
    const detailQuery = useGetProductActionMatrixRowQuery({
        productKey: editor?.row.product_key, moduleGroup: editor?.row.module_group,
    }, { skip: !editor });
    useEffect(() => {
        if (editor && detailQuery.error?.status === 404) {
            toast.error('This row no longer exists');
            setEditor(null);
            query.refetch();
            metaQuery.refetch();
        }
    }, [editor, detailQuery.error, query, metaQuery]);
    const data = query.currentData;
    const actions = data?.actions ?? EMPTY;
    const actionStats = data?.action_stats ?? {};
    const rows = data?.items ?? EMPTY;
    const moduleOptions = useMemo(
        () => tabs.filter((tab) => tab.key !== '__all__').map((tab) => ({ label: tab.label, value: tab.key })),
        [tabs],
    );
    const columns = useMemo(() => columnsFor(actions, moduleOptions), [actions, moduleOptions]);
    const filterColumns = useMemo(() => {
        const descriptors = {};
        for (const column of columns) {
            if (!column.meta?.filter) continue;
            descriptors[column.accessorKey ?? column.id] = column.meta.action
                ? { label: `#${column.meta.action.nbr}`, options: column.meta.filter.options }
                : { label: column.header, options: column.meta.filter.options };
        }
        return descriptors;
    }, [columns]);
    const onEdit = useCallback((row, actionNbr) => {
        if (canEdit && row.can_edit) setEditor({ row, actionNbr });
    }, [canEdit]);
    const tableMeta = useMemo(() => ({ onEdit, actions, canEdit }), [onEdit, actions, canEdit]);
    const table = useReactTable({
        data: rows,
        columns,
        meta: tableMeta,
        defaultColumn: { minSize: 0 },
        getRowId: (row) => `${row.product_key}::${row.module_group}`,
        getCoreRowModel: getCoreRowModel(),
    });
    const rowModel = table.getRowModel();
    const leafColumns = table.getAllLeafColumns();
    const columnStyle = (column) => vwColumnStyle(column, stickyColumns.has(column.id), leafColumns);
    const productColumns = leafColumns.filter((column) => !column.columnDef.meta?.action);
    const exportUrl = `/api/pypcs/product-action-matrix/export${moduleGroup ? `?module_group=${encodeURIComponent(moduleGroup)}` : ''}`;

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
        <TooltipProvider>
            <div className="flex min-w-0 flex-col gap-3 md:h-full md:min-h-0 md:overflow-hidden">
                <h1 className="sr-only">Quality Product Matrix</h1>
                {!isAuthenticated && <Link className="text-sm underline" to={loginPath(location.pathname + location.search)}>Log in to edit</Link>}
                <div className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Decision legend">
                    <span><span className="mr-1 inline-block size-3 bg-green-700 align-middle" />Yes</span>
                    <span><span className="mr-1 inline-block size-3 bg-red-600 align-middle" />Pending (CP)</span>
                    <span><span className="mr-1 inline-block size-3 bg-sky-500 align-middle" />No Go with approval</span>
                    <span><span className="mr-1 inline-block size-3 border bg-muted align-middle" />NA</span>
                    <span><span className="mr-1 inline-block size-3 border border-dashed border-border bg-status-success align-middle" />Draft</span>
                    <span>Evidence required for No Go decisions</span>
                </div>
                {metaQuery.isError && <div role="alert" className="text-sm text-destructive">Could not load module tabs. <Button type="button" variant="outline" onClick={metaQuery.refetch}>Retry</Button></div>}
                <LazyTabs tabs={tabs} activeKey={requestedModule ?? '__all__'} urlParam="module" loading={!metaQuery.currentData}
                    onChange={() => { tableState.resetOffset(); setEditor(null); }}
                    toolbarStart={(
                        <label className="flex cursor-pointer items-center gap-2 whitespace-nowrap text-sm">
                            <Checkbox checked={needsReview} onCheckedChange={(value) => { setNeedsReview(value === true); tableState.resetOffset(); }} />
                            Needs review only
                        </label>
                    )}
                    toolbarEnd={(
                        <>
                            <div className="relative w-64 max-w-[calc(100vw-5rem)]">
                                <SearchIcon className="absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" />
                                <Input type="search" aria-label="Search products, ProdGroup3 or module"
                                    placeholder="Search product, ProdGroup3, module" value={tableState.search}
                                    onChange={(event) => tableState.setSearch(event.target.value)} className="pl-9" />
                            </div>
                            <IconTooltipButton label="Export CSV" icon={DownloadIcon} asChild>
                                <a href={exportUrl} download />
                            </IconTooltipButton>
                        </>
                    )}
                    renderPanel={() => (
                    <>
                <span className="sr-only" role="status" aria-live="polite">{data?.total ?? 0} products found · {actions.length} actions</span>
                {data?.overall && (
                    <div className="flex flex-wrap items-center gap-x-4 gap-y-1 rounded-md border bg-muted/40 px-3 py-2 text-xs"
                        title="Completion = (Yes + No Go) / (actions - NA) · Proliferation = Yes / (actions - NA)">
                        <span className="font-semibold">Overall</span>
                        <span>Completion: <span className={`font-semibold ${rateColor(data.overall.completion_pct)}`}>{formatRate(data.overall.completion_pct)}</span></span>
                        <span>Proliferation: <span className={`font-semibold ${rateColor(data.overall.proliferation_pct)}`}>{formatRate(data.overall.proliferation_pct)}</span></span>
                        <span className="text-muted-foreground">{data.overall.decided} of {data.overall.applicable} applicable actions decided · {data.overall.yes} Yes</span>
                        <span className="text-muted-foreground">100% green · below 100% yellow</span>
                    </div>
                )}
                <ActiveFilters
                    filters={tableState.filters}
                    columns={filterColumns}
                    onRemove={(columnId) => tableState.setFilter(columnId, '')}
                    onClearAll={tableState.clearFilters}
                />

                {query.isError ? (
                    <div role="alert" className="rounded-md border border-destructive/30 p-5 text-sm text-destructive">
                        Could not load the product action matrix.{' '}
                        <Button type="button" variant="outline" onClick={query.refetch}>Retry</Button>
                    </div>
                ) : !data ? (
                    <div aria-label="Loading product action matrix" className="space-y-3 rounded-md border p-4">
                        <Skeleton className="h-20 w-full" />
                        {[1, 2, 3, 4].map((index) => <Skeleton key={index} className="h-14 w-full" />)}
                    </div>
                ) : (
                    <div aria-busy={query.isFetching} className={`min-h-[320px] min-w-0 max-w-full overflow-auto rounded-md border border-table-border md:min-h-0 md:flex-1 ${scrollbarClassName}`}>
                        {query.isFetching && <p className="sr-only" role="status">Updating matrix</p>}
                        {moduleGroup && tabs.find((tab) => tab.key === moduleGroup)?.action_count === 0 && <p className="p-4 text-sm text-muted-foreground">No actionable items tagged for {moduleGroup}.</p>}
                        <Table style={{ width: tableWidth(leafColumns) }} className="table-fixed border-separate border-spacing-0 text-xs">
                            <colgroup>
                                                        {leafColumns.map((column) => <col key={column.id} style={{ width: columnWidth(column) }} />)}
                            </colgroup>
                            <TableHeader className="sticky top-0 z-20 bg-table-header">
                                <TableRow className="bg-table-header hover:bg-table-header">
                                    {productColumns.filter((column) => stickyColumns.has(column.id)).map((column) => (
                                        <TableHead key={column.id} style={columnStyle(column)}
                                            className={`border-b border-r border-white/20 bg-table-header text-table-header-foreground ${stickyClass(column, true)}`} />
                                    ))}
                                    {productColumns.some((column) => !stickyColumns.has(column.id)) && (
                                        <TableHead colSpan={productColumns.filter((column) => !stickyColumns.has(column.id)).length}
                                            className="whitespace-nowrap border-b border-r border-white/20 bg-table-header text-right text-table-header-foreground">
                                            Excursion/FMEA IDN
                                        </TableHead>
                                    )}
                                    {actions.map((action, index) => {
                                        const column = leafColumns[productColumns.length + index];
                                        return (
                                            <TableHead key={action.nbr} style={columnStyle(column)}
                                                className="border-b border-r border-white/20 bg-table-header text-center font-semibold text-table-header-foreground [overflow-wrap:anywhere]">
                                                <div className="flex flex-col items-center gap-0.5">
                                                    <div className="inline-flex items-center justify-center gap-0.5">
                                                        <span className="whitespace-nowrap">{action.event_id || `#${action.nbr}`}</span>
                                                        {column && (
                                                            <ColumnHeaderMenu
                                                                iconOnly
                                                                title={column.columnDef.header}
                                                                filter={column.columnDef.meta?.filter}
                                                                filterValue={tableState.filters[column.id] ?? ''}
                                                                onFilterChange={(value) => tableState.setFilter(column.id, value)}
                                                            />
                                                        )}
                                                    </div>
                                                    <ActionProliferation stats={actionStats[String(action.nbr)]} />
                                                </div>
                                            </TableHead>
                                        );
                                    })}
                                </TableRow>
                                <TableRow className="bg-table-header hover:bg-table-header">
                                    {leafColumns.map((column) => {
                                        const isAction = Boolean(column.columnDef.meta?.action);
                                        return (
                                            <TableHead
                                                key={column.id}
                                                rowSpan={!isAction && actions.length ? 2 : undefined}
                                                aria-sort={column.columnDef.meta?.sortable ? (tableState.sort === column.id ? (tableState.dir === 'asc' ? 'ascending' : 'descending') : 'none') : undefined}
                                                style={columnStyle(column)}
                                                className={`border-b border-r border-white/20 bg-table-header font-semibold text-table-header-foreground ${isAction ? 'align-top' : 'align-middle'} ${stickyClass(column, true)}`}
                                            >
                                                {isAction ? (
                                                    <Tooltip>
                                                        <TooltipTrigger asChild>
                                                            <span lang="en" tabIndex={0} className="line-clamp-3 w-full cursor-help underline decoration-dotted underline-offset-2 [overflow-wrap:break-word] focus-visible:outline focus-visible:outline-2 focus-visible:outline-white">
                                                                {column.columnDef.header}
                                                            </span>
                                                        </TooltipTrigger>
                                                        <TooltipContent className="max-w-sm whitespace-pre-line break-words">
                                                            {column.columnDef.header}{'\n'}Reference: {stripUrls(column.columnDef.meta.action.reference) || '—'}{hasUrl(column.columnDef.meta.action.reference) ? ' (open the description popover for the link)' : ''}
                                                        </TooltipContent>
                                                    </Tooltip>
                                                ) : renderHeader(column)}
                                            </TableHead>
                                        );
                                    })}
                                </TableRow>
                                {actions.length > 0 && (
                                <TableRow className="bg-table-subheader hover:bg-table-subheader">
                                    {actions.map((action, index) => {
                                        const reference = String(action.reference || '').trim();
                                        const title = normalizeSpaces(stripUrls(action.actionable_item || ''));
                                        const detail = normalizeSpaces(stripUrls(action.description?.trim() || ''));
                                        const duplicate = isDuplicateDetail(title, detail);
                                        return (
                                            <TableHead key={action.nbr} style={columnStyle(leafColumns[productColumns.length + index])}
                                                className="h-[var(--table-subheader-h)] border-b border-r border-table-border bg-table-subheader align-top text-table-subheader-foreground">
                                                <Popover open={activeDescription === action.nbr}
                                                    onOpenChange={(open) => setActiveDescription(open ? action.nbr : null)}>
                                                    <PopoverTrigger asChild>
                                                        <button type="button" className="w-full rounded-sm text-left text-xs font-normal [overflow-wrap:anywhere] focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                                                            onFocus={(event) => {
                                                                if (event.currentTarget.matches(':focus-visible')) setActiveDescription(action.nbr);
                                                            }}
                                                            aria-label={`Details for ${action.event_id || `#${action.nbr}`}`}>
                                                            {duplicate ? (
                                                                <span className="inline-flex items-center gap-1 opacity-80">
                                                                    <Info aria-hidden="true" className="size-3 shrink-0" />
                                                                    Details
                                                                </span>
                                                            ) : <span className="line-clamp-2">{detail}</span>}
                                                        </button>
                                                    </PopoverTrigger>
                                                    <PopoverContent className="max-h-[min(70vh,28rem)] w-80 max-w-[calc(100vw-2rem)] overflow-auto text-sm" align="start">
                                                        <p className="font-medium">Actionable item</p>
                                                        <p className="whitespace-pre-wrap break-words">{action.actionable_item ? <LinkifiedText text={action.actionable_item} /> : '—'}</p>
                                                        <p className="mt-2 font-medium">Reference</p>
                                                        <p className="break-words">{reference ? <LinkifiedText text={reference} /> : '—'}</p>
                                                        <p className="mt-2 font-medium">Description</p>
                                                        <p className="whitespace-pre-wrap break-words">{action.description ? <LinkifiedText text={action.description} /> : '—'}</p>
                                                    </PopoverContent>
                                                </Popover>
                                            </TableHead>
                                        );
                                    })}
                                </TableRow>
                                )}
                            </TableHeader>
                            <TableBody>
                                {rowModel.rows.length ? rowModel.rows.map((row) => (
                                    <TableRow key={row.id} className="group even:bg-table-stripe hover:bg-table-hover">
                                        {row.getVisibleCells().map((cell) => (
                                            <TableCell key={cell.id} style={columnStyle(cell.column)}
                                                className={`border-b border-r border-table-border py-[var(--table-cell-pad-y)] align-top [overflow-wrap:break-word] ${stickyClass(cell.column)}`}>
                                                {flexRender(cell.column.columnDef.cell, cell.getContext())}
                                            </TableCell>
                                        ))}
                                    </TableRow>
                                )) : (
                                    <TableRow><TableCell colSpan={leafColumns.length} className="h-32 text-center text-muted-foreground">
                                        {data.total || tableState.search || needsReview || tableState.hasActiveFilters ? <>No matching products.{' '}
                                            <Button type="button" variant="outline" size="sm" onClick={() => { tableState.setSearch(''); tableState.clearFilters(); setNeedsReview(false); setSearchParams((previous) => {
                                                const next = new URLSearchParams(previous);
                                                next.delete('module');
                                                return next;
                                            }); tableState.resetOffset(); }}>Clear filters</Button>
                                        </> : 'No Product Info submissions yet'}
                                    </TableCell></TableRow>
                                )}
                            </TableBody>
                        </Table>
                    </div>
                )}
                {!query.isLoading && !query.isError && <ServerPagination label="Products" total={data?.total ?? 0}
                    limit={tableState.limit} offset={tableState.offset} onOffsetChange={tableState.setOffset}
                    onLimitChange={tableState.changeLimit} />}
                    </>
                )} />
                {canEdit && editor?.row.can_edit && (detailQuery.isFetching || detailQuery.isError || !detailQuery.currentData ? (
                    <Dialog open onOpenChange={(open) => !open && setEditor(null)}>
                        <DialogContent>
                            <DialogHeader>
                                <DialogTitle>Loading row</DialogTitle>
                                <DialogDescription>Loading the latest decisions for this product.</DialogDescription>
                            </DialogHeader>
                            {detailQuery.isError && detailQuery.error?.status !== 404 ? (
                                <div role="alert">Could not load this row. <Button type="button" onClick={detailQuery.refetch}>Retry</Button></div>
                            ) : <Skeleton className="h-32 w-full" />}
                        </DialogContent>
                    </Dialog>
                ) : <RowEditor key={`${editor.row.product_key}::${editor.row.module_group}`}
                    row={detailQuery.currentData.row} actions={detailQuery.currentData.actions} focusedAction={editor.actionNbr}
                    onReload={async () => (await detailQuery.refetch().unwrap()).row}
                    onClose={() => setEditor(null)} />)}
            </div>
        </TooltipProvider>
    );
}