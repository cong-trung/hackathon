import { useMemo, useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import { BracesIcon, DownloadIcon, RssIcon } from 'lucide-react';
import { useGetAdminChangesQuery } from '@/app/api/adminApi';
import DataTable from '@/shared/components/data-table/data-table';
import { Button } from '@/shared/components/ui/button';
import IconTooltipButton from '@/shared/components/icon-tooltip-button';
import LinkifiedText, { stripUrls } from '@/shared/components/linkified-text';
import { Input } from '@/shared/components/ui/input';
import { Form } from '@/shared/components/ui/form';
import { roleLabels } from '@/shared/hooks/useAuth';
import EntityHistorySheet from '../components/EntityHistorySheet';
import { entityTypeLabel, entityTypeLabels } from '../entityTypes';

const filtersSchema = z.object({
    entity_type: z.string(), entity_id: z.string().max(200), username: z.string().max(128),
    q: z.string().max(200), from: z.string(), to: z.string(),
}).refine((value) => !value.from || !value.to || value.from <= value.to, {
    message: 'From must be on or before To.', path: ['to'],
});
const emptyFilters = { entity_type: '', entity_id: '', username: '', q: '', from: '', to: '' };
const limit = 25;

function valueCell(value) {
    if (!value) return <span className="text-muted-foreground">—</span>;
    const plain = stripUrls(value);
    return plain.length > 80 ? <details className="max-w-56 break-words"><summary className="cursor-pointer">{plain.slice(0, 80)}…</summary>
        <LinkifiedText className="whitespace-pre-wrap" text={value} /></details> : <LinkifiedText className="break-words" text={value} />;
}

function buildColumns(onSelectEntity) {
    return [
    { accessorKey: 'changed_at', header: 'Time', cell: ({ row }) => <time dateTime={row.original.changed_at}>{new Date(row.original.changed_at).toLocaleString()}</time> },
    { accessorKey: 'username', header: 'User' },
    { accessorKey: 'role', header: 'Role', cell: ({ getValue }) => roleLabels[getValue()] || getValue() },
    { accessorKey: 'entity_type', header: 'Type', cell: ({ getValue }) => entityTypeLabel(getValue()) },
    { id: 'ticket', header: 'Ticket', cell: ({ row }) => <button type="button" className="break-words text-left underline decoration-dotted underline-offset-2 hover:text-primary"
        title={`Open change history for ${row.original.ticket_label || row.original.entity_id}`}
        onClick={() => onSelectEntity(row.original)}>{row.original.ticket_label || '—'} <span className="text-muted-foreground">({row.original.entity_id})</span></button> },
    { accessorKey: 'action', header: 'Action' },
    { accessorKey: 'field', header: 'Field' },
    { accessorKey: 'module_key', header: 'Module', cell: ({ getValue }) => getValue() || '—' },
    { id: 'change', header: 'Old → New', cell: ({ row }) => <div className="flex min-w-48 items-start gap-1">{valueCell(row.original.old_value)}<span aria-hidden="true">→</span>{valueCell(row.original.new_value)}</div> },
    ];
}

export default function ActivityTab({ active }) {
    const form = useForm({ resolver: zodResolver(filtersSchema), defaultValues: emptyFilters });
    const [filters, setFilters] = useState(emptyFilters);
    const [page, setPage] = useState(0);
    const [selectedEntity, setSelectedEntity] = useState(null);
    const columns = useMemo(() => buildColumns(setSelectedEntity), []);
    const { data, isFetching, isError, refetch } = useGetAdminChangesQuery({
        ...Object.fromEntries(Object.entries(filters).filter(([, value]) => value)), limit, offset: page * limit,
    }, { skip: !active });
    const exportParams = new URLSearchParams(Object.entries(filters).filter(([, value]) => value));

    return <section aria-label="Admin activity" className="space-y-4">
        <Form {...form}><form onSubmit={form.handleSubmit((values) => { setFilters(values); setPage(0); })} className="flex flex-wrap items-end gap-3">
            <label className="space-y-1 text-sm">Type<select className="block h-9 rounded border bg-background px-2" {...form.register('entity_type')}>
                <option value="">All types</option>{Object.entries(entityTypeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            </select></label>
            {[['entity_id', 'Ticket / entity ID'], ['username', 'User'], ['q', 'Search']].map(([key, label]) =>
                <label key={key} className="space-y-1 text-sm">{label}<Input className="w-40" {...form.register(key)} /></label>)}
            {[['from', 'From'], ['to', 'To']].map(([key, label]) =>
                <label key={key} className="space-y-1 text-sm">{label}<Input type="date" {...form.register(key)} /></label>)}
            <Button type="submit" size="sm">Apply filters</Button>
            <Button type="button" size="sm" variant="outline" onClick={() => { form.reset(emptyFilters); setFilters(emptyFilters); setPage(0); }}>Clear</Button>
            <IconTooltipButton label="Export CSV" icon={DownloadIcon} asChild><a download href={`/api/admin/changes/export.csv${exportParams.size ? `?${exportParams}` : ''}`} /></IconTooltipButton>
            <IconTooltipButton label="RSS feed" icon={RssIcon} asChild><a href={`/api/admin/changes/feed.rss${exportParams.size ? `?${exportParams}` : ''}`} target="_blank" rel="noreferrer" /></IconTooltipButton>
            <IconTooltipButton label="JSON feed" icon={BracesIcon} asChild><a href={`/api/admin/changes/feed.json${exportParams.size ? `?${exportParams}` : ''}`} target="_blank" rel="noreferrer" /></IconTooltipButton>
        </form></Form>
        {Object.values(form.formState.errors).map((error, index) => <p role="alert" key={index} className="text-sm text-destructive">{error.message}</p>)}
        {isError ? <div role="alert" className="text-sm text-destructive">Could not load activity. <Button type="button" variant="outline" onClick={refetch}>Retry</Button></div>
            : <>
                <p role="status" aria-live="polite" className={isFetching ? 'text-sm text-muted-foreground' : 'sr-only'}>{isFetching ? 'Loading activity...' : `${data?.total ?? 0} changes`}</p>
                <DataTable columns={columns} data={data?.items || []} paginationPageSize={1000} TablePagination={() => null} />
                <nav aria-label="Activity pages" className="flex items-center justify-end gap-3 text-sm">
                    <Button type="button" size="sm" variant="outline" disabled={page === 0 || isFetching} onClick={() => setPage((value) => value - 1)}>Previous</Button>
                    <span>Page {page + 1} of {Math.max(1, Math.ceil((data?.total || 0) / limit))}</span>
                    <Button type="button" size="sm" variant="outline" disabled={(page + 1) * limit >= (data?.total || 0) || isFetching} onClick={() => setPage((value) => value + 1)}>Next</Button>
                </nav>
            </>}
        <EntityHistorySheet
            key={selectedEntity ? `${selectedEntity.entity_type}:${selectedEntity.entity_id}` : 'closed'}
            open={Boolean(selectedEntity)}
            onOpenChange={(open) => { if (!open) setSelectedEntity(null); }}
            entityType={selectedEntity?.entity_type}
            entityId={selectedEntity?.entity_id}
        />
    </section>;
}
