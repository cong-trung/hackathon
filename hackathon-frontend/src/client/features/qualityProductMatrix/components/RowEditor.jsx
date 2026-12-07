import { useRef, useState } from 'react';
import { useForm, useWatch } from 'react-hook-form';
import { zodResolver } from '@hookform/resolvers/zod';
import { z } from 'zod';
import { Paperclip, X } from 'lucide-react';
import { toast } from 'sonner';
import { authErrorMessage } from '@/shared/hooks/useAuth';
import LinkifiedText, { stripUrls } from '@/shared/components/linkified-text';

import {
    useUpdateProductActionMatrixRowMutation,
    useUploadProductActionMatrixEvidenceMutation,
} from '@/app/api/productActionMatrixApi';
import {
    AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
    AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/shared/components/ui/alert-dialog';
import { Badge } from '@/shared/components/ui/badge';
import { Button } from '@/shared/components/ui/button';
import {
    Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle,
} from '@/shared/components/ui/dialog';
import {
    Form, FormControl, FormField, FormItem, FormLabel, FormMessage,
} from '@/shared/components/ui/form';
import {
    Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from '@/shared/components/ui/select';
import { Textarea } from '@/shared/components/ui/textarea';
import { scrollbarClassName } from '@/shared/utils/scrollbar';

const schema = z.object({
    cells: z.array(z.object({
        status: z.enum(['Yes', 'Pending', 'NoGo', 'NA']),
        comment: z.string().trim().max(2000, 'Max 2000 characters.'),
        evidence: z.array(z.string()),
    })),
});

function savedCell(row, action) {
    const cell = row.cells?.[action.nbr];
    return { status: cell?.status || 'Pending', comment: cell?.comment ?? '', evidence: [...(cell?.evidence ?? [])] };
}

function sameEvidence(left, right) {
    const a = left ?? [];
    const b = right ?? [];
    return a.length === b.length && a.every((name, index) => name === b[index]);
}

function readFileAsBase64(file) {
    return new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result ?? '').split(',').pop() ?? '');
        reader.onerror = () => reject(reader.error ?? new Error('Could not read the file.'));
        reader.readAsDataURL(file);
    });
}

function isChanged(row, action, cell) {
    const saved = savedCell(row, action);
    return cell?.status !== saved.status
        || cell?.comment?.trim() !== saved.comment
        || !sameEvidence(cell?.evidence, saved.evidence);
}

function shouldSend(row, action, cell, mode) {
    return isChanged(row, action, cell) || (mode === 'final' && row.cells?.[action.nbr]?.decision_state === 'draft');
}

function mapError(error, form, sentIndices) {
    const detail = error?.data?.detail;
    const entries = Array.isArray(detail)
        ? detail.map(({ loc, msg }) => ({
            field: loc?.filter((part) => part !== 'body').reduce((path, part) =>
                typeof part === 'number' ? `${path}[${part}]` : path ? `${path}.${part}` : part, ''),
            message: msg,
        }))
        : detail?.field ? [detail] : [];
    let mapped = false;
    let firstField;
    entries.forEach(({ field, message }) => {
        const match = /^cells\[(\d+)\]\.(status|comment|evidence|action_nbr)$/.exec(field);
        if (match && sentIndices[Number(match[1])] !== undefined) {
            const index = sentIndices[Number(match[1])];
            const name = `cells.${index}.${match[2] === 'action_nbr' ? 'status' : match[2]}`;
            form.setError(name, {
                type: 'server', message: String(message),
            });
            firstField ??= name;
            mapped = true;
        }
    });
    if (firstField) form.setFocus(firstField);
    if (!mapped) toast.error(entries[0]?.message ?? (typeof detail === 'string' ? detail : 'Could not save the row.'));
}

function ActionEditor({ action, index, cell, saved, form, focusRef, focused, uploading, onAttachEvidence }) {
    const inputRef = useRef(null);
    const status = useWatch({ control: form.control, name: `cells.${index}.status` });
    return (
        <div className="grid gap-3 border-b py-4 sm:grid-cols-[minmax(0,1fr)_8rem]">
            <div className="min-w-0">
                <p className="text-xs font-semibold text-muted-foreground">
                    {action.event_id || `#${action.nbr}`}
                    {saved?.decision_state === 'draft' && <Badge variant="outline" className="ml-2 text-[0.625rem]">Draft</Badge>}
                </p>
                <p className="mt-1 line-clamp-3 text-sm" title={stripUrls(action.actionable_item)}><LinkifiedText text={action.actionable_item} /></p>
                {saved?.not_applicable && <p className="mt-1 text-xs text-muted-foreground">
                    {saved.suggested_comment ? <LinkifiedText text={saved.suggested_comment} /> : 'Auto: not applicable to this product type'}{' '}
                    <span className="opacity-80">(NA preset - override if needed)</span>
                </p>}
            </div>
            <FormField control={form.control} name={`cells.${index}.status`} render={({ field }) => (
                <FormItem>
                    <FormLabel className="sr-only">{action.event_id || `#${action.nbr}`} status</FormLabel>
                    <Select value={field.value} onValueChange={(value) => field.onChange(value)}>
                        <FormControl><SelectTrigger ref={focused ? focusRef : undefined}><SelectValue /></SelectTrigger></FormControl>
                        <SelectContent>
                            <SelectItem value="Yes"><span className="flex items-center gap-2"><span aria-hidden="true" className="size-2.5 rounded-full bg-green-600" />Yes</span></SelectItem>
                            <SelectItem value="Pending"><span className="flex items-center gap-2"><span aria-hidden="true" className="size-2.5 rounded-full bg-red-600" />Pending (CP)</span></SelectItem>
                            <SelectItem value="NoGo"><span className="flex items-center gap-2"><span aria-hidden="true" className="size-2.5 rounded-full bg-sky-500" />No Go with approval</span></SelectItem>
                            <SelectItem value="NA"><span className="flex items-center gap-2"><span aria-hidden="true" className="size-2.5 rounded-full bg-muted-foreground/40" />NA</span></SelectItem>
                        </SelectContent>
                    </Select>
                    <FormMessage />
                </FormItem>
            )} />
            <FormField control={form.control} name={`cells.${index}.comment`} render={({ field }) => (
                <FormItem className="sm:col-span-2">
                    <FormLabel className="sr-only">{action.event_id || `#${action.nbr}`} comment</FormLabel>
                    <FormControl><Textarea rows={2} maxLength={2000} placeholder="Comment when reviewed" {...field} /></FormControl>
                    <FormMessage />
                </FormItem>
            )} />
            <FormField control={form.control} name={`cells.${index}.evidence`} render={({ field }) => (
                <FormItem className="sm:col-span-2">
                    <div className="flex flex-wrap items-center gap-2">
                        <FormLabel className="text-xs font-medium text-muted-foreground">Evidence</FormLabel>
                        {status === 'NoGo' && <span className="text-xs text-destructive">Required for No Go with approval</span>}
                        {(field.value ?? []).map((name) => (
                            <span key={name} className="inline-flex max-w-[16rem] items-center gap-1 rounded-full border bg-muted px-2 py-0.5 text-[0.6875rem]">
                                <span className="truncate" title={name}>{name}</span>
                                <button type="button" className="text-muted-foreground hover:text-foreground" aria-label={`Remove evidence ${name}`}
                                    onClick={() => field.onChange((field.value ?? []).filter((entry) => entry !== name))}>
                                    <X aria-hidden="true" className="size-3" />
                                </button>
                            </span>
                        ))}
                        <Button type="button" variant="outline" size="sm" className="h-6 gap-1 px-2 text-xs" disabled={uploading}
                            onClick={() => inputRef.current?.click()}>
                            <Paperclip aria-hidden="true" className="size-3" />{uploading ? 'Uploading…' : 'Attach'}
                        </Button>
                        <input ref={inputRef} type="file" multiple className="hidden" aria-label="Attach evidence files"
                            onChange={(event) => {
                                const files = Array.from(event.target.files ?? []);
                                event.target.value = '';
                                if (files.length) onAttachEvidence(action, index, files);
                            }} />
                    </div>
                    <FormMessage />
                </FormItem>
            )} />
        </div>
    );
}

export default function RowEditor({ row, actions, focusedAction, onClose, onReload }) {
    const applicable = actions.filter((action) => action.modules?.some((module) =>
        module.toLowerCase() === row.module_group?.toLowerCase()));
    const focusRef = useRef(null);
    const cancelRef = useRef(null);
    const [confirmDiscard, setConfirmDiscard] = useState(false);
    const [conflict, setConflict] = useState(null);
    const [reloading, setReloading] = useState(false);
    const [loadedRow, setLoadedRow] = useState(row);
    const form = useForm({
        resolver: zodResolver(schema),
        defaultValues: {
            cells: applicable.map((action) => savedCell(loadedRow, action)),
        },
    });
    const { isDirty } = form.formState;
    const cells = useWatch({ control: form.control, name: 'cells' });
    const [updateRow, { isLoading: saving }] = useUpdateProductActionMatrixRowMutation();
    const [uploadEvidence] = useUploadProductActionMatrixEvidenceMutation();
    const [uploadingActions, setUploadingActions] = useState(() => new Set());
    const changed = applicable.some((action, index) => isChanged(loadedRow, action, cells?.[index]));
    const hasDrafts = applicable.some((action) => loadedRow.cells?.[action.nbr]?.decision_state === 'draft');

    function requestClose() {
        if (saving || reloading) return;
        if (isDirty) setConfirmDiscard(true);
        else onClose();
    }

    async function reloadLatest() {
        setReloading(true);
        try {
            const latest = await onReload();
            setLoadedRow(latest);
            form.reset({
                cells: applicable.map((action) => savedCell(latest, action)),
            });
            setConflict(null);
        } catch {
            toast.error('Could not reload the row. Please try again.');
        } finally {
            setReloading(false);
        }
    }

    function onInvalid(errors) {
        const index = errors.cells?.findIndex((cell) => cell?.status || cell?.comment || cell?.evidence);
        if (index >= 0) form.setFocus(`cells.${index}.${errors.cells[index].status ? 'status' : 'comment'}`);
    }

    function handleSave(mode) {
        void form.handleSubmit((values) => onSubmit(values, mode), onInvalid)();
    }

    async function onSubmit(values, mode) {
        if (mode === 'final') {
            const result = schema.superRefine((data, context) => {
                applicable.forEach((action, index) => {
                    const cell = data.cells[index];
                    if (cell && shouldSend(loadedRow, action, cell, 'final') && cell.status && !cell.comment) {
                        context.addIssue({ code: 'custom', path: ['cells', index, 'comment'], message: 'Comment is required for a decision.' });
                    }
                    if (cell && shouldSend(loadedRow, action, cell, 'final') && cell.status === 'NoGo' && !(cell.evidence ?? []).length) {
                        context.addIssue({ code: 'custom', path: ['cells', index, 'evidence'], message: 'Evidence is required for No Go with approval.' });
                    }
                });
            }).safeParse(values);
            if (!result.success) {
                result.error.issues.forEach((issue) => form.setError(issue.path.join('.'), { type: 'manual', message: issue.message }));
                form.setFocus(result.error.issues[0].path.join('.'));
                return;
            }
        }
        const sentIndices = [];
        const changes = applicable.flatMap((action, index) => {
            const cell = values.cells[index];
            if (!shouldSend(loadedRow, action, cell, mode)) return [];
            sentIndices.push(index);
            const version = loadedRow.cells?.[action.nbr]?.version;
            return [{ action_nbr: action.nbr, status: cell.status, comment: cell.comment,
                evidence: cell.evidence ?? [], ...(version ? { expected_version: version } : {}) }];
        });
        if (!changes.length) return;
        try {
            await updateRow({
                product_key: loadedRow.product_key,
                module_group: loadedRow.module_group,
                mode,
                cells: changes,
            }).unwrap();
            toast.success(mode === 'draft' ? 'Draft saved.' : 'Saved.');
            onClose();
        } catch (error) {
            if (error?.status === 401 || error?.status === 403) {
                toast.error(authErrorMessage(error));
            } else if (error?.status === 409 && error.data?.detail?.code === 'conflict') {
                setConflict(error.data.detail);
            } else {
                mapError(error, form, sentIndices);
            }
        }
    }

    async function attachEvidence(action, index, files) {
        setUploadingActions((previous) => new Set(previous).add(action.nbr));
        try {
            for (const file of files) {
                try {
                    const content_base64 = await readFileAsBase64(file);
                    const result = await uploadEvidence({
                        product_key: loadedRow.product_key,
                        module_group: loadedRow.module_group,
                        action_nbr: action.nbr,
                        filename: file.name,
                        content_base64,
                    }).unwrap();
                    const name = `cells.${index}.evidence`;
                    form.setValue(name, [...(form.getValues(name) ?? []), result.filename], { shouldDirty: true, shouldValidate: true });
                    toast.success(`Evidence uploaded: ${result.filename}`);
                } catch (error) {
                    const message = error?.status === 401 || error?.status === 403
                        ? authErrorMessage(error)
                        : error?.data?.detail?.message ?? error?.message ?? 'Could not upload the evidence file.';
                    toast.error(`${file.name}: ${message}`);
                }
            }
        } finally {
            setUploadingActions((previous) => {
                const next = new Set(previous);
                next.delete(action.nbr);
                return next;
            });
        }
    }

    return (
        <Dialog open onOpenChange={(open) => !open && requestClose()}>
            <DialogContent className="flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-3xl flex-col overflow-hidden p-0"
                onInteractOutside={(event) => { if (confirmDiscard) event.preventDefault(); }}
                onEscapeKeyDown={(event) => { if (confirmDiscard) event.preventDefault(); }}
                onOpenAutoFocus={(event) => {
                    if (focusedAction !== null) {
                        event.preventDefault();
                        focusRef.current?.focus();
                    }
                }}>
                <DialogHeader className="px-6 pt-6 pr-12">
                    <DialogTitle>{loadedRow.product_name} · {loadedRow.module_group}</DialogTitle>
                    <DialogDescription>Review actions for this product.</DialogDescription>
                </DialogHeader>
                <Form {...form}>
                    <form onSubmit={(event) => { event.preventDefault(); handleSave('final'); }} className="flex min-h-0 flex-col">
                        {conflict && (
                            <div role="alert" className="mx-6 rounded border border-destructive/30 p-3 text-sm text-destructive">
                                <p>{conflict.message}</p>
                                {conflict.conflicts?.length > 0 && (
                                    <ul className="mt-1 list-disc pl-5">
                                        {conflict.conflicts.map(({ action_nbr, current }) => {
                                            const action = applicable.find((entry) => entry.nbr === action_nbr);
                                            return (
                                                <li key={action_nbr}>
                                                    {action?.event_id || `#${action_nbr}`}: changed by {current?.updated_by || 'unknown'}
                                                    {current?.updated_at && ` at ${new Date(current.updated_at).toLocaleString()}`}
                                                </li>
                                            );
                                        })}
                                    </ul>
                                )}
                                <Button type="button" variant="outline" className="mt-2" onClick={reloadLatest} disabled={reloading}>
                                    {reloading ? 'Reloading...' : 'Reload latest'}
                                </Button>
                            </div>
                        )}
                        <div className={`min-h-0 overflow-y-auto px-6 ${scrollbarClassName}`}>
                            {applicable.map((action, index) => (
                                <ActionEditor key={action.nbr} action={action} index={index}
                                    cell={cells?.[index]} saved={loadedRow.cells?.[action.nbr]} form={form} focusRef={focusRef}
                                    focused={action.nbr === focusedAction} uploading={uploadingActions.has(action.nbr)}
                                    onAttachEvidence={attachEvidence} />
                            ))}
                        </div>
                        <div className="flex shrink-0 justify-end gap-2 border-t bg-background px-6 py-4">
                            <Button ref={cancelRef} type="button" variant="outline" onClick={requestClose} disabled={saving}>Cancel</Button>
                            <Button type="button" variant="outline" onClick={() => handleSave('draft')} disabled={saving || reloading || Boolean(conflict) || !changed}>
                                Save draft
                            </Button>
                            <Button type="submit" disabled={saving || reloading || Boolean(conflict) || (!changed && !hasDrafts)}>
                                Save
                            </Button>
                        </div>
                    </form>
                </Form>
            </DialogContent>
            <AlertDialog open={confirmDiscard} onOpenChange={setConfirmDiscard}>
                <AlertDialogContent onCloseAutoFocus={(event) => {
                    event.preventDefault();
                    cancelRef.current?.focus();
                }}>
                    <AlertDialogHeader>
                        <AlertDialogTitle>Discard unsaved changes?</AlertDialogTitle>
                        <AlertDialogDescription>Your changes will be lost.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                        <AlertDialogCancel>Keep editing</AlertDialogCancel>
                        <AlertDialogAction onClick={onClose}>Discard</AlertDialogAction>
                    </AlertDialogFooter>
                </AlertDialogContent>
            </AlertDialog>
        </Dialog>
    );
}