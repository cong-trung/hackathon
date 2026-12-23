import { useState } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { useForm } from 'react-hook-form';
import { z } from 'zod';
import {
    useCreateAdminWatchMutation,
    useDeleteAdminWatchMutation,
    useGetAdminWatchesQuery,
    useUpdateAdminWatchMutation,
} from '@/app/api/adminApi';
import DataTable from '@/shared/components/data-table/data-table';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Form } from '@/shared/components/ui/form';
import { entityTypeLabel, entityTypeLabels } from '../entityTypes';

const emptyWatch = { entity_type: '', entity_id: '', username: '', notify_email: '' };
const watchesSchema = z.object({
    entity_type: z.string(),
    entity_id: z.string().max(200),
    username: z.string().max(128),
    notify_email: z.string().max(254),
}).refine((value) => Boolean(value.entity_type || value.entity_id.trim() || value.username.trim()), {
    message: 'Set at least one of entity type, entity ID, or username.', path: ['entity_id'],
}).refine((value) => !value.notify_email.trim() || /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(value.notify_email.trim()), {
    message: 'Enter a valid email address, or leave it blank to use your account email.', path: ['notify_email'],
});

function watchErrorMessage(failure) {
    const detail = failure?.data?.detail;
    if (detail?.message) return detail.message;
    if (Array.isArray(detail)) return detail[0]?.msg ?? 'Check the watch values.';
    if (failure?.status === 403) return 'Only admins can manage watch rules.';
    return 'Something went wrong. Please try again.';
}

function scopeText(watch) {
    const parts = [];
    if (watch.entity_type) parts.push(`Type: ${entityTypeLabel(watch.entity_type)}`);
    if (watch.entity_id) parts.push(`Entity: ${watch.entity_id}`);
    if (watch.username) parts.push(`User: ${watch.username}`);
    return parts.join(' · ') || '—';
}

function buildColumns({ onToggle, onDelete, busy }) {
    return [
        { accessorKey: 'created_at', header: 'Created', cell: ({ row }) => row.original.created_at
            ? <time dateTime={row.original.created_at}>{new Date(row.original.created_at).toLocaleString()}</time> : '—' },
        { accessorKey: 'created_by', header: 'Created by' },
        { id: 'scope', header: 'Scope', cell: ({ row }) => <span className="break-words">{scopeText(row.original)}</span> },
        { accessorKey: 'notify_email', header: 'Notify' },
        { accessorKey: 'last_notified_at', header: 'Last notified', cell: ({ row }) => row.original.last_notified_at
            ? <time dateTime={row.original.last_notified_at}>{new Date(row.original.last_notified_at).toLocaleString()}</time> : '—' },
        { id: 'active', header: 'Status', cell: ({ row }) => row.original.active === 'true'
            ? <span className="text-xs font-medium text-emerald-700">Active</span>
            : <span className="text-xs font-medium text-muted-foreground">Paused</span> },
        { id: 'actions', header: 'Actions', cell: ({ row }) => <div className="flex flex-wrap gap-2">
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => onToggle(row.original)}>
                {row.original.active === 'true' ? 'Pause' : 'Activate'}
            </Button>
            <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => onDelete(row.original)}>Delete</Button>
        </div> },
    ];
}

export default function WatchesTab({ active }) {
    const form = useForm({ resolver: zodResolver(watchesSchema), defaultValues: emptyWatch });
    const [message, setMessage] = useState('');
    const [error, setError] = useState('');
    const { data, isLoading, isFetching, isError, refetch } = useGetAdminWatchesQuery(undefined, { skip: !active });
    const [createWatch, createState] = useCreateAdminWatchMutation();
    const [updateWatch, updateState] = useUpdateAdminWatchMutation();
    const [deleteWatch, deleteState] = useDeleteAdminWatchMutation();
    const busy = createState.isLoading || updateState.isLoading || deleteState.isLoading;
    const columns = buildColumns({
        busy,
        onToggle: async (watch) => {
            setMessage('');
            setError('');
            try {
                await updateWatch({ watchId: watch.watch_id, active: watch.active !== 'true' }).unwrap();
            } catch (failure) {
                setError(watchErrorMessage(failure));
            }
        },
        onDelete: async (watch) => {
            setMessage('');
            setError('');
            try {
                await deleteWatch(watch.watch_id).unwrap();
            } catch (failure) {
                setError(watchErrorMessage(failure));
            }
        },
    });

    async function submit(values) {
        setMessage('');
        setError('');
        try {
            const result = await createWatch({
                entity_type: values.entity_type,
                entity_id: values.entity_id.trim(),
                username: values.username.trim(),
                notify_email: values.notify_email.trim(),
            }).unwrap();
            setMessage(`Watch created — notifications go to ${result.watch.notify_email}.`);
            form.reset(emptyWatch);
        } catch (failure) {
            setError(watchErrorMessage(failure));
        }
    }

    return <section aria-label="Change watch rules" className="space-y-4">
        <p className="text-sm text-muted-foreground">
            Email a recipient when the change log records an event matching a rule. Leave the email blank to notify your account email.
        </p>
        <Form {...form}>
            <form onSubmit={form.handleSubmit(submit)} className="flex flex-wrap items-end gap-3">
                <label className="space-y-1 text-sm">Type
                    <select className="block h-9 rounded border bg-background px-2" {...form.register('entity_type')}>
                        <option value="">Any type</option>
                        {Object.entries(entityTypeLabels).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
                    </select>
                </label>
                {[['entity_id', 'Ticket / entity ID'], ['username', 'Changed by (username)'], ['notify_email', 'Notify email (optional)']].map(([key, label]) =>
                    <label key={key} className="space-y-1 text-sm">{label}<Input className="w-44" {...form.register(key)} /></label>)}
                <Button type="submit" size="sm" disabled={busy}>{busy ? 'Working...' : 'Create watch'}</Button>
            </form>
        </Form>
        {Object.values(form.formState.errors).map((formError, index) => <p role="alert" key={index} className="text-sm text-destructive">{formError.message}</p>)}
        {message && <p role="status" className="text-sm">{message}</p>}
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {isLoading ? <p role="status" className="text-sm text-muted-foreground">Loading watch rules...</p>
            : isError ? <div role="alert" className="text-sm text-destructive">Could not load watch rules. <Button type="button" variant="outline" size="sm" onClick={refetch}>Retry</Button></div>
            : <>
                <p role="status" aria-live="polite" className={isFetching ? 'text-sm text-muted-foreground' : 'sr-only'}>{isFetching ? 'Loading watch rules...' : `${data?.total ?? 0} watch rule(s)`}</p>
                {(data?.items ?? []).length === 0
                    ? <p className="text-sm text-muted-foreground">No watch rules yet. Create one above, or from an entity&apos;s history in the Activity tab.</p>
                    : <DataTable columns={columns} data={data?.items || []} paginationPageSize={1000} TablePagination={() => null} />}
            </>}
    </section>;
}
