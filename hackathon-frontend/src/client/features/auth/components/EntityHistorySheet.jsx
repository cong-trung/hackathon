import { useMemo, useState } from 'react';
import { useCreateAdminWatchMutation, useGetAdminEntityHistoryQuery } from '@/app/api/adminApi';
import { Badge } from '@/shared/components/ui/badge';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from '@/shared/components/ui/sheet';
import { roleLabels } from '@/shared/hooks/useAuth';
import { entityTypeLabel } from '../entityTypes';

function displayValue(value) {
    return value ? value : '—';
}

function versionLabel(version) {
    const when = version.changed_at ? new Date(version.changed_at).toLocaleString() : '';
    return `v${version.version} · ${when} · ${version.username || 'unknown'}`;
}

function snapshotMap(version) {
    return new Map((version?.snapshot ?? []).map((item) => [item.key, item.value]));
}

function watchErrorMessage(failure) {
    const detail = failure?.data?.detail;
    if (detail?.message) return detail.message;
    if (Array.isArray(detail)) return detail[0]?.msg ?? 'Check the watch values.';
    return 'Could not create the watch. Please try again.';
}

export default function EntityHistorySheet({ open, onOpenChange, entityType, entityId }) {
    const skip = !open || !entityType || !entityId;
    const { data, isLoading, isError, refetch } = useGetAdminEntityHistoryQuery(
        { entity_type: entityType, entity_id: entityId },
        { skip },
    );
    const versions = useMemo(() => data?.versions ?? [], [data?.versions]);
    const [fromVersion, setFromVersion] = useState('');
    const [toVersion, setToVersion] = useState('');
    const [watchUsername, setWatchUsername] = useState('');
    const [watchMessage, setWatchMessage] = useState('');
    const [watchError, setWatchError] = useState('');
    const [createWatch, watchState] = useCreateAdminWatchMutation();

    const lastVersion = versions.length;
    const effectiveTo = toVersion ? Math.min(Number(toVersion), lastVersion) : lastVersion;
    const effectiveFrom = fromVersion
        ? Math.min(Number(fromVersion), lastVersion)
        : Math.max(1, lastVersion - 1);

    const comparison = useMemo(() => {
        if (!lastVersion) return { changes: [], totalFields: 0 };
        const before = snapshotMap(versions[effectiveFrom - 1]);
        const after = snapshotMap(versions[effectiveTo - 1]);
        const meta = new Map((data?.fields ?? []).map((item) => [item.key, item]));
        const keys = [...new Set([...before.keys(), ...after.keys()])].sort();
        const changes = [];
        for (const key of keys) {
            const fromValue = before.get(key) ?? '';
            const toValue = after.get(key) ?? '';
            if (fromValue === toValue) continue;
            const info = meta.get(key) ?? { key, field: key, module_key: '' };
            changes.push({ ...info, fromValue, toValue });
        }
        return { changes, totalFields: keys.length };
    }, [data?.fields, effectiveFrom, effectiveTo, lastVersion, versions]);

    async function handleCreateWatch() {
        setWatchMessage('');
        setWatchError('');
        try {
            const result = await createWatch({
                entity_type: entityType,
                entity_id: entityId,
                username: watchUsername.trim(),
            }).unwrap();
            setWatchMessage(`Watch created — notifications go to ${result.watch.notify_email}.`);
            setWatchUsername('');
        } catch (failure) {
            setWatchError(watchErrorMessage(failure));
        }
    }

    return (
        <Sheet open={open} onOpenChange={onOpenChange}>
            <SheetContent side="right" className="flex w-full flex-col gap-4 overflow-y-auto sm:max-w-2xl">
                <SheetHeader className="pr-8 text-left">
                    <SheetTitle>{data?.ticket_label || entityId || 'Entity history'}</SheetTitle>
                    <SheetDescription>
                        {entityTypeLabel(entityType)} · <span className="break-all">{entityId}</span>
                    </SheetDescription>
                </SheetHeader>
                {isLoading ? (
                    <p role="status" className="text-sm text-muted-foreground">Loading history...</p>
                ) : isError ? (
                    <div role="alert" className="text-sm text-destructive">
                        Could not load entity history.{' '}
                        <Button type="button" variant="outline" size="sm" onClick={refetch}>Retry</Button>
                    </div>
                ) : !data || data.total_changes === 0 ? (
                    <p className="text-sm text-muted-foreground">No change-log rows recorded for this entity.</p>
                ) : (
                    <>
                        <section aria-label="Version comparison" className="space-y-2">
                            <h3 className="text-sm font-semibold">Compare versions</h3>
                            <div className="flex flex-wrap items-end gap-3 text-sm">
                                <label className="space-y-1">From
                                    <select
                                        className="block h-9 rounded border bg-background px-2"
                                        value={String(effectiveFrom)}
                                        onChange={(event) => setFromVersion(event.target.value)}
                                    >
                                        {versions.map((version) => (
                                            <option key={version.version} value={version.version}>{versionLabel(version)}</option>
                                        ))}
                                    </select>
                                </label>
                                <label className="space-y-1">To
                                    <select
                                        className="block h-9 rounded border bg-background px-2"
                                        value={String(effectiveTo)}
                                        onChange={(event) => setToVersion(event.target.value)}
                                    >
                                        {versions.map((version) => (
                                            <option key={version.version} value={version.version}>{versionLabel(version)}</option>
                                        ))}
                                    </select>
                                </label>
                            </div>
                            <p role="status" className="text-sm text-muted-foreground">
                                {comparison.changes.length} of {comparison.totalFields} tracked field(s) differ between v{effectiveFrom} and v{effectiveTo}.
                            </p>
                            {comparison.changes.length > 0 && (
                                <div className="overflow-x-auto rounded border">
                                    <table className="w-full text-left text-sm">
                                        <thead>
                                            <tr className="border-b bg-muted/40">
                                                <th className="p-2 font-medium">Field</th>
                                                <th className="p-2 font-medium">Module</th>
                                                <th className="p-2 font-medium">From (v{effectiveFrom})</th>
                                                <th className="p-2 font-medium">To (v{effectiveTo})</th>
                                            </tr>
                                        </thead>
                                        <tbody>
                                            {comparison.changes.map((change) => (
                                                <tr key={change.key} className="border-b last:border-b-0">
                                                    <td className="p-2 align-top font-mono text-xs">{change.field}</td>
                                                    <td className="p-2 align-top">{change.module_key || '—'}</td>
                                                    <td className="max-w-52 break-words p-2 align-top">{displayValue(change.fromValue)}</td>
                                                    <td className="max-w-52 break-words p-2 align-top">{displayValue(change.toValue)}</td>
                                                </tr>
                                            ))}
                                        </tbody>
                                    </table>
                                </div>
                            )}
                        </section>

                        <section aria-label="Watch this entity" className="space-y-2 rounded border p-3">
                            <h3 className="text-sm font-semibold">Watch this entity</h3>
                            <p className="text-xs text-muted-foreground">
                                Email you when a matching change is recorded. Leave the username blank to watch every user.
                            </p>
                            <div className="flex flex-wrap items-end gap-2">
                                <label className="space-y-1 text-sm">Only when changed by
                                    <Input
                                        className="w-40"
                                        value={watchUsername}
                                        onChange={(event) => setWatchUsername(event.target.value)}
                                        placeholder="any user"
                                    />
                                </label>
                                <Button type="button" size="sm" disabled={watchState.isLoading} onClick={handleCreateWatch}>
                                    {watchState.isLoading ? 'Saving...' : 'Create watch'}
                                </Button>
                            </div>
                            {watchMessage && <p role="status" className="text-sm">{watchMessage}</p>}
                            {watchError && <p role="alert" className="text-sm text-destructive">{watchError}</p>}
                        </section>

                        <section aria-label="Version timeline" className="space-y-2">
                            <h3 className="text-sm font-semibold">Timeline</h3>
                            <ol className="space-y-3">
                                {[...versions].reverse().map((version) => (
                                    <li key={version.request_id || version.version} className="rounded border p-3">
                                        <div className="flex flex-wrap items-center gap-2 text-sm">
                                            <Badge variant="outline">v{version.version}</Badge>
                                            <span className="font-medium">{version.username || 'unknown'}</span>
                                            <span className="text-muted-foreground">{roleLabels[version.role] || version.role}</span>
                                            <time className="text-muted-foreground" dateTime={version.changed_at}>
                                                {version.changed_at ? new Date(version.changed_at).toLocaleString() : '—'}
                                            </time>
                                        </div>
                                        <ul className="mt-2 space-y-1 text-sm">
                                            {(version.changes ?? []).map((change, index) => (
                                                <li key={`${change.key}-${index}`} className="break-words">
                                                    <span className="font-mono text-xs">
                                                        {change.field}{change.module_key ? ` [${change.module_key}]` : ''}
                                                    </span>
                                                    <span className="mx-1 text-muted-foreground">:</span>
                                                    {displayValue(change.old_value)} → {displayValue(change.new_value)}
                                                </li>
                                            ))}
                                        </ul>
                                    </li>
                                ))}
                            </ol>
                        </section>
                    </>
                )}
            </SheetContent>
        </Sheet>
    );
}
