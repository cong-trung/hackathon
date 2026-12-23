import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import { ArrowDownUp, ArrowDown, ArrowUp, ArrowLeft, RefreshCw, SearchIcon } from 'lucide-react';
import { Link, useLocation, useSearchParams } from 'react-router-dom';
import store from '@/app/store';
import { apiSlice } from '@/app/api/apiSlice';
import { useGetSubmissionsMetaQuery, useGetSubmissionsPageQuery } from '@/app/api/pypcsSubmissionsApi';
import { authErrorMessage, loginPath, useAuth } from '@/shared/hooks/useAuth';
import ServerPagination from '@/shared/components/data-table/ServerPagination';
import LazyTabs from '@/shared/components/lazy-tabs/LazyTabs';
import useServerTable from '@/shared/hooks/useServerTable';
import { Button } from '@/shared/components/ui/button';
import { Input } from '@/shared/components/ui/input';
import IconTooltipButton from '@/shared/components/icon-tooltip-button';
import LinkifiedText from '@/shared/components/linkified-text';
import { mergeSubmissionTabs } from '../tabs.config';

const API_BASE = '/api';

async function requestJson(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, options);
    const text = await response.text();

    if (!response.ok) {
        if (response.status === 401 && options.method) {
            store.dispatch(apiSlice.util.invalidateTags(['Auth']));
        }
        const error = new Error(text || response.statusText);
        error.status = response.status;
        try { error.detail = JSON.parse(text)?.detail; } catch { error.detail = undefined; }
        throw error;
    }

    if (!text) {
        return {};
    }

    return JSON.parse(text);
}

function detailMessage(error) {
    if (typeof error.detail === 'string') return error.detail;
    if (typeof error.detail?.message === 'string') return error.detail.message;
    if (Array.isArray(error.detail)) {
        return error.detail.map((entry) => entry.msg || entry.message).filter(Boolean).join('; ') || 'Please try again.';
    }
    return 'Please try again.';
}

function buildMatrixRows(detail) {
    const cells = detail?.cells || [];
    const rowsByQuestion = {};

    cells.forEach((cell) => {
        if (!rowsByQuestion[cell.question_id]) {
            rowsByQuestion[cell.question_id] = {
                question_id: cell.question_id,
                display_label: cell.display_label || cell.question_id,
                description: cell.description || '',
                role: cell.role || '',
                is_general_info: Boolean(cell.is_general_info),
                sort_order: Number(cell.sort_order || 0),
                cells: {},
            };
        }

        rowsByQuestion[cell.question_id].cells[cell.module_key] = cell;
    });

    const rows = Object.values(rowsByQuestion);
    rows.sort((left, right) => left.sort_order - right.sort_order);
    return rows;
}

function displayAnswer(questionId, answer, fieldType) {
    return questionId === 'operation' || questionId === 'prodgroup3' || fieldType === 'multiselect'
        ? (answer || '').split('|').join(', ') : answer;
}

const statusLabels = { draft: 'Draft', waiting_me: 'Waiting for ME', final: 'Final' };

export default function PYPCSSubmissionsReview({
    onContinueEditing = () => {},
    modeSwitch,
} = {}) {
    const [selectedDetail, setSelectedDetail] = useState(null);
    const refreshButton = useRef(null);
    const listScrollRef = useRef(null);
    const listScrollTopRef = useRef(0);
    const lastViewedIdRef = useRef(null);
    const wasDetailOpenRef = useRef(false);
    const detailFocusPendingRef = useRef(false);
    const detailHeadingRef = useRef(null);
    const [loading, setLoading] = useState(false);
    const [detailLoading, setDetailLoading] = useState(false);
    const [statusMessage, setStatusMessage] = useState('');
    const [statusKind, setStatusKind] = useState('success');
    const [pendingDeleteId, setPendingDeleteId] = useState(null);
    const { isAuthenticated, isME } = useAuth();
    const location = useLocation();
    const [searchParams, setSearchParams] = useSearchParams();
    const detailId = searchParams.get('detail');
    const isDetailView = Boolean(detailId);
    const [history, setHistory] = useState([]);
    const [historyError, setHistoryError] = useState('');
    const [assignedOnly, setAssignedOnly] = useState(false);
    const tableState = useServerTable({ tabKey: searchParams.get('tab') });
    const metaQuery = useGetSubmissionsMetaQuery();
    const tabs = mergeSubmissionTabs(metaQuery.currentData);
    const requestedTab = searchParams.get('tab') ?? 'all';
    const activeTab = tabs.some((tab) => tab.key === requestedTab) ? requestedTab : 'all';
    const listQuery = useGetSubmissionsPageQuery({
        ...tableState.args, status: activeTab === 'all' ? undefined : activeTab,
        assigned_to_me: isME && assignedOnly ? true : undefined,
    }, { skip: !metaQuery.currentData || metaQuery.isError });
    const submissions = listQuery.currentData?.items ?? [];
    const visibleSubmissions = submissions;

    function changeSort(key) {
        tableState.changeSort(key);
    }

    function sortHeader(key, label) {
        const direction = tableState.sort === key ? (tableState.dir === 'asc' ? 'ascending' : 'descending') : 'none';
        const Icon = direction === 'ascending' ? ArrowUp : direction === 'descending' ? ArrowDown : ArrowDownUp;
        return (
            <th scope="col" aria-sort={direction} className="sticky top-0 z-10 border-b border-r border-white/20 bg-table-header p-3 text-table-header-foreground">
                <button type="button" onClick={() => changeSort(key)}
                    className="inline-flex items-center gap-1 rounded-sm text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white">
                    {label}<Icon aria-hidden="true" className="size-4 shrink-0" />
                </button>
            </th>
        );
    }

    const matrixRows = useMemo(() => {
        const varianceIds = new Set(
            (selectedDetail?.general_info || [])
                .filter((item) => item.has_module_variance)
                .map((item) => item.question_id),
        );
        return buildMatrixRows(selectedDetail)
            .filter((row) => !row.is_general_info || varianceIds.has(row.question_id));
    }, [selectedDetail]);

    async function loadSubmissions() {
        setStatusMessage('');

        try {
            await Promise.all([metaQuery.refetch().unwrap(), listQuery.refetch().unwrap()]);
            return true;
        } catch (error) {
            setStatusKind('error');
            setStatusMessage(`Failed to load submissions: ${error.message}`);
            return false;
        }
    }

    const openSubmissionDetail = useCallback((submissionId) => {
        if (!isDetailView) {
            listScrollTopRef.current = listScrollRef.current?.scrollTop ?? 0;
        }
        lastViewedIdRef.current = submissionId;
        setPendingDeleteId(null);
        setStatusMessage('');
        setSearchParams((previous) => {
            const next = new URLSearchParams(previous);
            next.delete('submission');
            next.set('detail', submissionId);
            return next;
        });
    }, [isDetailView, setSearchParams]);

    const closeSubmissionDetail = useCallback(({ replace = false } = {}) => {
        setPendingDeleteId(null);
        setSearchParams((previous) => {
            if (!previous.has('detail')) return previous;
            const next = new URLSearchParams(previous);
            next.delete('detail');
            return next;
        }, { replace });
    }, [setSearchParams]);

    async function loadSubmissionDetail(submissionId, { signal } = {}) {
        setDetailLoading(true);
        setStatusMessage('');

        try {
            const result = await requestJson(
                `/pypcs/submissions/${encodeURIComponent(submissionId)}`,
                { signal },
            );

            if (signal?.aborted) return;
            setSelectedDetail(result);
            setHistory([]);
            setHistoryError('');
            try {
                const entries = await requestJson(
                    `/pypcs/submissions/${encodeURIComponent(submissionId)}/history`,
                    { signal },
                );
                if (signal?.aborted) return;
                setHistory(Array.isArray(entries) ? entries : entries.items || []);
            } catch (historyLoadError) {
                if (historyLoadError.name === 'AbortError' || signal?.aborted) return;
                setHistoryError('Unable to load edit history.');
            }
        } catch (error) {
            if (error.name === 'AbortError' || signal?.aborted) return;
            setSelectedDetail(null);
            setHistory([]);
            setHistoryError('');
            if (error.status === 404) {
                closeSubmissionDetail({ replace: true });
                if (await loadSubmissions()) {
                    setStatusKind('error');
                    setStatusMessage('This submission no longer exists. The list has been refreshed.');
                }
                return;
            }
            setStatusKind('error');
            setStatusMessage(
                `Failed to load submission detail: ${detailMessage(error)}`,
            );
        } finally {
            if (!signal?.aborted) setDetailLoading(false);
        }
    }

    useEffect(() => {
        if (!detailId) {
            setSelectedDetail(null);
            setHistory([]);
            setHistoryError('');
            setPendingDeleteId(null);
            setDetailLoading(false);
            return undefined;
        }

        detailFocusPendingRef.current = true;
        const controller = new AbortController();
        loadSubmissionDetail(detailId, { signal: controller.signal });
        return () => controller.abort();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [detailId]);

    useEffect(() => {
        if (!isDetailView) return undefined;

        function handleKeyDown(event) {
            if (event.key !== 'Escape' || event.defaultPrevented) return;
            if (document.querySelector('[role="dialog"], [role="alertdialog"]')) return;
            const active = document.activeElement;
            if (active && ['INPUT', 'TEXTAREA', 'SELECT'].includes(active.tagName)) return;
            if (pendingDeleteId) {
                setPendingDeleteId(null);
                return;
            }
            closeSubmissionDetail();
        }

        window.addEventListener('keydown', handleKeyDown);
        return () => window.removeEventListener('keydown', handleKeyDown);
    }, [isDetailView, pendingDeleteId, closeSubmissionDetail]);

    useEffect(() => {
        if (!isDetailView || detailLoading || !selectedDetail) return;
        if (!detailFocusPendingRef.current) return;
        detailFocusPendingRef.current = false;
        detailHeadingRef.current?.focus();
    }, [isDetailView, detailLoading, selectedDetail]);

    useLayoutEffect(() => {
        if (isDetailView) {
            wasDetailOpenRef.current = true;
            return;
        }
        if (!wasDetailOpenRef.current) return;
        wasDetailOpenRef.current = false;
        if (listScrollRef.current) {
            listScrollRef.current.scrollTop = listScrollTopRef.current;
        }
        const viewedId = lastViewedIdRef.current;
        const viewButton = viewedId
            ? listScrollRef.current?.querySelector(`[data-view-submission="${CSS.escape(viewedId)}"]`)
            : null;
        if (viewButton) {
            viewButton.focus();
        } else {
            refreshButton.current?.focus();
        }
    }, [isDetailView]);

    useEffect(() => {
        listScrollTopRef.current = 0;
    }, [
        tableState.search,
        tableState.sort,
        tableState.dir,
        tableState.limit,
        tableState.offset,
        activeTab,
        assignedOnly,
    ]);

    function requestDeleteSubmission(submissionId) {
        const submission = submissions.find((item) => item.submission_id === submissionId);
        if (!(selectedDetail?.submission?.submission_id === submissionId
            ? selectedDetail.permissions?.can_delete : submission?.can_delete)) return;
        setPendingDeleteId(submissionId);
    }

    function cancelDeleteSubmission() {
        setPendingDeleteId(null);
    }

    async function confirmDeleteSubmission(submissionId) {
        setLoading(true);
        setStatusMessage('');

        try {
            await requestJson(`/pypcs/submissions/${submissionId}`, {
                method: 'DELETE',
            });
            store.dispatch(apiSlice.util.invalidateTags(['PYPCSSubmissions']));
            tableState.resetOffset();

            if (detailId === submissionId || selectedDetail?.submission?.submission_id === submissionId) {
                lastViewedIdRef.current = null;
                listScrollTopRef.current = 0;
                setSelectedDetail(null);
                closeSubmissionDetail({ replace: true });
            }

            setPendingDeleteId(null);
            if (await loadSubmissions()) {
                setStatusKind('success');
                setStatusMessage('Submission deleted.');
            }
        } catch (error) {
            if (error.status === 404) {
                setPendingDeleteId(null);
                if (detailId === submissionId || selectedDetail?.submission?.submission_id === submissionId) {
                    lastViewedIdRef.current = null;
                    listScrollTopRef.current = 0;
                    setSelectedDetail(null);
                    closeSubmissionDetail({ replace: true });
                }
                if (await loadSubmissions()) {
                    setStatusKind('success');
                    setStatusMessage('Submission was already deleted; list refreshed.');
                }
                return;
            }
            if (error.status !== 401 && error.status !== 403) {
                setPendingDeleteId(null);
                await loadSubmissions();
            }
            setStatusKind('error');
            setStatusMessage(error.status === 401 || error.status === 403
                ? authErrorMessage(error) : `Failed to delete submission: ${typeof error.detail === 'string' ? error.detail : error.message}`);
        } finally {
            setLoading(false);
        }
    }

    function renderDeleteControl(submissionId) {
        if (!submissionId) return null;
        if (!(selectedDetail?.submission?.submission_id === submissionId
            ? selectedDetail.permissions?.can_delete
            : submissions.find((item) => item.submission_id === submissionId)?.can_delete)) return null;
        if (pendingDeleteId === submissionId) {
            return (
                <div className="flex items-center gap-1">
                    <span className="text-xs text-destructive">Delete?</span>

                    <button
                        type="button"
                        className="rounded-md bg-destructive px-2 py-1 text-xs text-destructive-foreground disabled:opacity-50"
                        onClick={() => confirmDeleteSubmission(submissionId)}
                        disabled={loading}
                    >
                        Yes
                    </button>

                    <button
                        type="button"
                        className="rounded-md border px-2 py-1 text-xs"
                        onClick={cancelDeleteSubmission}
                        disabled={loading}
                    >
                        No
                    </button>
                </div>
            );
        }

        return (
            <button
                type="button"
                className="rounded-md border border-destructive px-3 py-1 text-destructive disabled:opacity-50"
                onClick={() => requestDeleteSubmission(submissionId)}
                disabled={loading}
            >
                Delete
            </button>
        );
    }

    function renderMatrixDetail(moduleColumns) {
        if ((selectedDetail?.cells || []).length === 0) {
            return null;
        }

        return (
            <div className="max-h-[min(70vh,calc(100dvh-14rem))] min-h-[280px] overflow-auto rounded-md border border-table-border bg-card">
                <table className="w-full border-separate border-spacing-0 text-sm">
                    <thead className="text-left text-table-header-foreground">
                        <tr>
                            <th
                                scope="col"
                                className="sticky top-0 z-30 min-w-52 border-b border-r border-white/20 bg-table-header p-3 md:left-0 md:shadow-[2px_0_4px_-2px_rgba(0,0,0,0.2)]"
                            >
                                Question
                            </th>
                            <th
                                scope="col"
                                className="sticky top-0 z-20 min-w-64 max-w-sm border-b border-r border-white/20 bg-table-header p-3"
                            >
                                Description
                            </th>
                            <th
                                scope="col"
                                className="sticky top-0 z-20 w-20 min-w-20 border-b border-r border-white/20 bg-table-header p-3 text-center"
                            >
                                Role
                            </th>
                            {moduleColumns.map((moduleKey) => (
                                <th
                                    key={moduleKey}
                                    scope="col"
                                    className="sticky top-0 z-20 min-w-40 border-b border-r border-white/20 bg-table-header p-3 text-center"
                                >
                                    {moduleKey}
                                </th>
                            ))}
                        </tr>
                    </thead>
                    <tbody>
                        {matrixRows.length === 0 ? (
                            <tr>
                                <td
                                    className="p-3 text-sm text-muted-foreground"
                                    colSpan={3 + moduleColumns.length}
                                >
                                    No module-specific answers recorded for this submission.
                                </td>
                            </tr>
                        ) : null}
                        {matrixRows.map((row) => (
                            <tr key={row.question_id} className="group even:bg-table-stripe hover:bg-table-hover">
                                <th
                                    scope="row"
                                    className="border-b border-r border-table-border bg-table-frozen p-3 text-left align-top font-medium text-foreground [overflow-wrap:anywhere] group-hover:bg-table-hover md:sticky md:left-0 md:z-10 md:shadow-[2px_0_4px_-2px_rgba(0,0,0,0.12)]"
                                >
                                    {row.display_label}
                                </th>
                                <td className="border-b border-r border-table-border bg-table-subheader p-3 align-top text-xs text-table-subheader-foreground [overflow-wrap:anywhere]">
                                    <LinkifiedText text={row.description} />
                                </td>
                                <td className="border-b border-r border-table-border p-3 text-center align-top font-medium">
                                    {row.role}
                                </td>
                                {moduleColumns.map((moduleKey) => {
                                    const cell = row.cells[moduleKey];
                                    if (!cell) {
                                        return (
                                            <td
                                                key={moduleKey}
                                                className="border-b border-r border-table-border bg-muted p-3 text-center align-top text-xs text-muted-foreground"
                                            >
                                                N/A
                                            </td>
                                        );
                                    }
                                    return (
                                        <td
                                            key={moduleKey}
                                            className="border-b border-r border-table-border bg-background p-3 align-top [overflow-wrap:anywhere]"
                                        >
                                            <LinkifiedText text={displayAnswer(row.question_id, cell.answer, cell.field_type)} />
                                        </td>
                                    );
                                })}
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        );
    }

    function renderOldAnswerDetail() {
        const generalInfoIds = new Set((selectedDetail?.general_info || [])
            .map((item) => item.question_id));
        const answers = (selectedDetail?.answers || [])
            .filter((answer) => !generalInfoIds.has(answer.question_id));

        if (answers.length === 0) {
            return null;
        }

        return (
            <div className="max-h-[min(70vh,calc(100dvh-14rem))] min-h-[280px] overflow-auto rounded-md border border-table-border bg-card">
                <table className="w-full border-separate border-spacing-0 text-sm">
                    <thead className="text-left text-table-header-foreground">
                        <tr>
                            <th scope="col" className="sticky top-0 z-20 border-b border-r border-white/20 bg-table-header p-3">Question</th>
                            <th scope="col" className="sticky top-0 z-20 border-b border-r border-white/20 bg-table-header p-3">Answer</th>
                            <th scope="col" className="sticky top-0 z-20 border-b border-r border-white/20 bg-table-header p-3">Role</th>
                            <th scope="col" className="sticky top-0 z-20 border-b border-r border-white/20 bg-table-header p-3">Applies To</th>
                        </tr>
                    </thead>

                    <tbody>
                        {answers.map((answer) => (
                            <tr
                                key={`${answer.submission_id}-${answer.question_id}`}
                                className="border-t even:bg-table-stripe hover:bg-table-hover"
                            >
                                <td className="border-b border-r border-table-border p-3">
                                    {answer.display_label || answer.question_id}
                                </td>
                                <td className="border-b border-r border-table-border p-3">
                                    <LinkifiedText text={displayAnswer(answer.question_id, answer.answer, answer.field_type)} />
                                </td>
                                <td className="border-b border-r border-table-border p-3">{answer.role}</td>
                                <td className="border-b border-r border-table-border p-3">
                                    {(answer.applies_to || []).join(', ')}
                                </td>
                            </tr>
                        ))}
                    </tbody>
                </table>
            </div>
        );
    }

    function renderGeneralInfo() {
        const items = selectedDetail?.general_info || [];
        if (!items.length) {
            return null;
        }

        return (
            <section className="rounded-md border border-table-border bg-card p-3" aria-label="General info">
                <h3 className="text-xs font-semibold">General info</h3>
                <dl className="mt-1.5 grid grid-cols-2 gap-x-3 gap-y-1 text-xs sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
                    {items.map((item) => (
                        <div
                            key={item.question_id}
                            className={`min-w-0 ${item.field_type === 'textarea' ? 'col-span-2 lg:col-span-2 xl:col-span-3' : ''}`}
                        >
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">{item.display_label}</dt>
                            <dd className={`[overflow-wrap:anywhere] ${item.field_type === 'textarea' ? 'whitespace-pre-wrap' : ''}`}>
                                {item.answer
                                    ? (
                                        <LinkifiedText text={displayAnswer(
                                            item.question_id, item.answer, item.field_type,
                                        )} />
                                    )
                                    : '—'}
                                {item.has_module_variance ? (
                                    <span className="ml-1 text-xs text-status-warning-foreground">
                                        (varies by module — see matrix below)
                                    </span>
                                ) : null}
                            </dd>
                        </div>
                    ))}
                </dl>
            </section>
        );
    }

    function statusPillClass(status) {
        if (status === 'draft') return 'bg-status-warning text-status-warning-foreground';
        if (status === 'waiting_me') return 'bg-status-info text-status-info-foreground';
        return 'bg-status-success text-status-success-foreground';
    }

    function renderSubmissionDetail() {
        if (!selectedDetail) {
            return null;
        }

        const submission = selectedDetail.submission || {};
        const hasCells = (selectedDetail.cells || []).length > 0;
        const generalInfoIds = new Set((selectedDetail.general_info || [])
            .map((item) => item.question_id));
        const hasAnswers = (selectedDetail.answers || [])
            .some((answer) => !generalInfoIds.has(answer.question_id));
        const selectedModules = submission.selected_modules || [];
        const moduleColumns = selectedModules.length > 0
            ? selectedModules
            : [...new Set((selectedDetail.cells || []).map((cell) => cell.module_key).filter(Boolean))];
        const meReview = selectedDetail.me_review;

        return (
            <>
                <div className="rounded-md border border-table-border bg-card p-3">
                    <div className="flex flex-wrap items-baseline justify-between gap-2 border-b pb-2">
                        <div className="min-w-0">
                            <h2
                                ref={detailHeadingRef}
                                tabIndex={-1}
                                className="text-sm font-semibold text-foreground focus:outline-none"
                            >
                                Submission Detail{submission.product_name ? ` — ${submission.product_name}` : ''}
                            </h2>
                            <p className="mt-0.5 break-all font-mono text-xs text-muted-foreground">
                                ID: {submission.submission_id || detailId}
                            </p>
                        </div>
                        <div className="flex flex-wrap items-center gap-2 text-sm">
                            <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusPillClass(submission.status)}`}>
                                {statusLabels[submission.status] || submission.status}
                            </span>
                            {submission.status === 'waiting_me' && meReview?.total > 0 ? (
                                <span
                                    className={`rounded-full border px-2 py-0.5 text-xs ${meReview.complete
                                        ? 'border-status-success-foreground/40 bg-status-success text-status-success-foreground'
                                        : 'text-muted-foreground'}`}
                                    title={meReview.pending?.length
                                        ? `Pending ME review: ${meReview.pending.join(', ')}`
                                        : 'All MEs reviewed'}
                                >
                                    {meReview.complete
                                        ? 'Ready for final'
                                        : `ME review ${meReview.reviewed_count}/${meReview.total}`}
                                </span>
                            ) : null}
                        </div>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-x-3 gap-y-1 text-xs sm:grid-cols-4 lg:grid-cols-5">
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Product</dt>
                            <dd className="[overflow-wrap:anywhere]">{submission.product_name}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">ProdGroup3</dt>
                            <dd className="[overflow-wrap:anywhere]">{displayAnswer('prodgroup3', submission.prodgroup3)}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Operation</dt>
                            <dd className="[overflow-wrap:anywhere]">{displayAnswer('operation', submission.operation)}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Modules</dt>
                            <dd className="[overflow-wrap:anywhere]">{selectedModules.length > 0 ? selectedModules.join(', ') : '—'}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Submitted by</dt>
                            <dd className="[overflow-wrap:anywhere]">{submission.submitted_by || '—'}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Role</dt>
                            <dd className="[overflow-wrap:anywhere]">{submission.role || '—'}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Created at</dt>
                            <dd className="[overflow-wrap:anywhere]">{submission.created_at || '—'}</dd>
                        </div>
                        <div className="min-w-0">
                            <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Updated at</dt>
                            <dd className="[overflow-wrap:anywhere]">{submission.updated_at || '—'}</dd>
                        </div>
                        {submission.previous_id ? (
                            <div className="min-w-0">
                                <dt className="text-[0.6875rem] leading-tight font-medium text-muted-foreground">Revision of</dt>
                                <dd>
                                    <button
                                        type="button"
                                        className="break-all rounded-sm font-mono text-xs underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                                        onClick={() => openSubmissionDetail(submission.previous_id)}
                                    >
                                        {submission.previous_id}
                                    </button>
                                </dd>
                            </div>
                        ) : null}
                        {selectedDetail.superseded_by ? (
                            <div className="min-w-0 text-status-warning-foreground">
                                <dt className="text-[0.6875rem] leading-tight font-medium">Superseded by</dt>
                                <dd>
                                    <button
                                        type="button"
                                        className="break-all rounded-sm font-mono text-xs underline-offset-2 hover:underline focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                                        onClick={() => openSubmissionDetail(selectedDetail.superseded_by)}
                                    >
                                        {selectedDetail.superseded_by}
                                    </button>
                                </dd>
                            </div>
                        ) : null}
                    </dl>
                </div>

                {renderGeneralInfo()}

                {hasCells ? renderMatrixDetail(moduleColumns) : null}

                {!hasCells && hasAnswers ? renderOldAnswerDetail() : null}

                {!hasCells && !hasAnswers ? (
                    <div className="rounded-md border border-table-border bg-card p-4 text-sm text-muted-foreground">
                        No answers or matrix cells found for this submission.
                    </div>
                ) : null}

                <section className="rounded-md border border-table-border bg-card p-4 text-sm" aria-label="Edit history">
                    <h3 className="font-medium">Edit history</h3>
                    {historyError ? <p role="alert">{historyError}</p> : null}
                    {!historyError && !history.length ? <p className="text-muted-foreground">No edits yet</p> : null}
                    {history.length ? <ul className="mt-2 space-y-2">{history.map((entry) => (
                        <li key={entry.history_id} className="border-b pb-2">
                            <span className="font-medium">{entry.action}</span>{' · '}
                            <time dateTime={entry.changed_at}>{new Date(entry.changed_at).toLocaleString()}</time>{' · '}
                            {entry.changed_by}
                            {entry.reason ? <p className="text-muted-foreground"><LinkifiedText text={entry.reason} /></p> : null}
                        </li>
                    ))}</ul> : null}
                </section>
            </>
        );
    }

    return (
        <div className="flex min-w-0 flex-col gap-3 md:min-h-0 md:flex-1 md:overflow-hidden">
            <div className="flex shrink-0 flex-wrap items-center gap-2">
                <h1 className="sr-only">Product Info</h1>
                {modeSwitch}
                {isDetailView ? (
                    <>
                        <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            onClick={() => closeSubmissionDetail()}
                        >
                            <ArrowLeft className="mr-1.5 size-4" aria-hidden="true" />
                            Back to submissions
                        </Button>
                        <div className="ml-auto flex flex-wrap items-center gap-2">
                            {selectedDetail?.permissions?.can_edit ? (
                                <Button
                                    type="button"
                                    size="sm"
                                    variant="outline"
                                    onClick={() => onContinueEditing(selectedDetail.submission.submission_id)}
                                >
                                    {selectedDetail.submission?.status === 'final' ? 'Edit (revise)' : 'Continue Editing'}
                                </Button>
                            ) : null}
                            {renderDeleteControl(selectedDetail?.submission?.submission_id)}
                            {!isAuthenticated && (
                                <Link className="text-sm underline" to={loginPath(location.pathname + location.search)}>
                                    Log in to edit
                                </Link>
                            )}
                            {selectedDetail?.submission?.status === 'final' && isAuthenticated && !selectedDetail?.permissions?.can_edit && (
                                <span className="text-sm text-muted-foreground">Only TI or admins can edit final submissions</span>
                            )}
                            <IconTooltipButton
                                label="Refresh submission detail"
                                icon={RefreshCw}
                                type="button"
                                onClick={() => detailId && loadSubmissionDetail(detailId)}
                                disabled={loading || detailLoading}
                            />
                        </div>
                    </>
                ) : (
                    <div className="ml-auto flex flex-wrap items-center gap-2">
                        <div className="relative">
                            <label htmlFor="review-search" className="sr-only">
                                Search
                            </label>
                            <SearchIcon
                                className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground"
                                aria-hidden="true"
                            />
                            <Input
                                id="review-search"
                                type="search"
                                placeholder="Search submissions"
                                className="w-full pl-9 md:w-64"
                                value={tableState.search}
                                onChange={(event) => tableState.setSearch(event.target.value)}
                            />
                        </div>
                        {isME && <label className="flex items-center gap-1 text-sm"><input type="checkbox" checked={assignedOnly}
                            onChange={(event) => { setAssignedOnly(event.target.checked); tableState.resetOffset(); }} />Assigned to me ({metaQuery.currentData?.assigned_to_me_count ?? 0})</label>}
                        <span className="sr-only" role="status" aria-live="polite">
                            {listQuery.currentData?.total ?? 0} submissions found
                        </span>
                        <IconTooltipButton
                            ref={refreshButton}
                            label="Refresh"
                            icon={RefreshCw}
                            type="button"
                            onClick={loadSubmissions}
                            disabled={loading || listQuery.isFetching}
                        />
                    </div>
                )}
            </div>

            {(loading || detailLoading || statusMessage) ? (
                <div className="shrink-0 text-sm" role={statusKind === 'error' && statusMessage ? 'alert' : 'status'} aria-live="polite">
                    {statusMessage.length > 180 ? (
                        <details className={statusKind === 'error' ? 'text-destructive' : ''}>
                            <summary className="cursor-pointer">{statusKind === 'error' ? 'Request failed. Show details' : 'Show message'}</summary>
                            <p className="mt-1 whitespace-pre-wrap break-words">{statusMessage}</p>
                        </details>
                    ) : (
                        <span className={statusKind === 'error' ? 'text-destructive' : ''}>
                            {(loading || detailLoading) ? 'Working... ' : ''}{statusMessage}
                        </span>
                    )}
                </div>
            ) : null}

            {metaQuery.isError && <p role="alert" className="text-sm text-destructive">Could not load submission tabs. <Button type="button" variant="outline" onClick={metaQuery.refetch}>Retry</Button></p>}
            {isDetailView ? (
                <div className="min-h-0 flex-1 space-y-4 overflow-y-auto pr-1">
                    {detailLoading && !selectedDetail ? (
                        <div className="flex min-h-[240px] items-center justify-center rounded-md border border-table-border bg-card p-6 text-sm text-muted-foreground" role="status" aria-live="polite">
                            Loading submission detail...
                        </div>
                    ) : null}
                    {!detailLoading && !selectedDetail ? (
                        <div className="flex min-h-[240px] flex-col items-center justify-center gap-2 rounded-md border border-table-border bg-card p-6 text-center text-sm text-muted-foreground" role="status">
                            <p>Unable to show this submission.</p>
                            <Button type="button" size="sm" variant="outline" onClick={() => closeSubmissionDetail()}>
                                Back to submissions
                            </Button>
                        </div>
                    ) : null}
                    {selectedDetail ? renderSubmissionDetail() : null}
                </div>
            ) : (
            <LazyTabs tabs={tabs} activeKey={requestedTab} loading={!metaQuery.currentData} onChange={() => tableState.resetOffset()} renderPanel={() => (
            <>
            <div ref={listScrollRef} className="min-h-[320px] min-w-0 overflow-auto rounded-md border border-table-border bg-card md:min-h-0 md:flex-1">
                {visibleSubmissions.length === 0 ? (
                    <div className="flex h-full min-h-[320px] flex-col items-center justify-center gap-2 p-4 text-center text-sm text-muted-foreground">
                        <p>{listQuery.isError ? 'Unable to load submissions.' : listQuery.isLoading || listQuery.isFetching || loading ? 'Loading submissions...'
                            : (listQuery.currentData?.total ?? 0) === 0 && !tableState.search && !assignedOnly && activeTab === 'all'
                                ? 'No submissions found.' : 'No matching submissions.'}</p>
                        {listQuery.isError ? <Button type="button" variant="outline" size="sm" onClick={listQuery.refetch}>Retry</Button> : null}
                        {!listQuery.isFetching && (tableState.search || assignedOnly || activeTab !== 'all') && !listQuery.isError ? (
                            <Button type="button" variant="outline" size="sm" onClick={() => { tableState.setSearch(''); setAssignedOnly(false); tableState.resetOffset(); }}>Clear filters</Button>
                        ) : null}
                    </div>
                ) : (
                    <table className="w-full min-w-[64rem] border-separate border-spacing-0 text-sm">
                    <thead className="text-left text-table-header-foreground">
                        <tr>
                            {sortHeader('created_at', 'Created At')}
                            {sortHeader('status', 'Status')}
                            {sortHeader('product_name', 'Product')}
                            {sortHeader('prodgroup3', 'ProdGroup3')}
                            {['Operation', 'Modules', 'Role', 'Submitted By', 'Action'].map((label) => (
                                <th key={label} scope="col" className="sticky top-0 z-10 border-b border-r border-white/20 bg-table-header p-3">{label}</th>
                            ))}
                        </tr>
                    </thead>

                    <tbody>
                        {visibleSubmissions.map((item) => {
                            const isDraft = item.status === 'draft';

                            return (
                                <tr
                                    key={item.submission_id}
                                    className="border-t even:bg-table-stripe hover:bg-table-hover"
                                >
                                    <td className="border-b border-r border-table-border p-3">{item.created_at}</td>
                                    <td className="border-b border-r border-table-border p-3">
                                        <div className="flex flex-col items-start gap-1">
                                            <span
                                                className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                                                    isDraft ? 'bg-status-warning text-status-warning-foreground'
                                                        : item.status === 'waiting_me' ? 'bg-status-info text-status-info-foreground'
                                                            : 'bg-status-success text-status-success-foreground'
                                                }`}
                                            >
                                                {statusLabels[item.status] || item.status}
                                            </span>
                                            {item.status === 'waiting_me' && item.me_review?.total > 0 ? (
                                                <span
                                                    className={`rounded-full border px-2 py-0.5 text-xs ${item.me_review.complete
                                                        ? 'border-status-success-foreground/40 bg-status-success text-status-success-foreground'
                                                        : 'text-muted-foreground'}`}
                                                    title={item.me_review.pending?.length
                                                        ? `Pending ME review: ${item.me_review.pending.join(', ')}`
                                                        : 'All MEs reviewed'}
                                                >
                                                    {item.me_review.complete
                                                        ? 'Ready for final'
                                                        : `ME review ${item.me_review.reviewed_count}/${item.me_review.total}`}
                                                </span>
                                            ) : null}
                                            {item.superseded_by ? (
                                                <span
                                                    className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground"
                                                    title={`Superseded by ${item.superseded_by}`}
                                                >
                                                    Superseded
                                                </span>
                                            ) : null}
                                            {item.previous_id ? (
                                                <span
                                                    className="rounded-full border px-2 py-0.5 text-xs text-muted-foreground"
                                                    title={`Revision of ${item.previous_id}`}
                                                >
                                                    Rev of {item.previous_id.slice(0, 8)}
                                                </span>
                                            ) : null}
                                        </div>
                                    </td>
                                    <td className="border-b border-r border-table-border p-3">{item.product_name}</td>
                                    <td className="border-b border-r border-table-border p-3">{displayAnswer('prodgroup3', item.prodgroup3)}</td>
                                    <td className="border-b border-r border-table-border p-3">{displayAnswer('operation', item.operation)}</td>
                                    <td className="border-b border-r border-table-border p-3">
                                        {(item.selected_modules || []).join(
                                            ', ',
                                        )}
                                    </td>
                                    <td className="border-b border-r border-table-border p-3">{item.role}</td>
                                    <td className="border-b border-r border-table-border p-3">
                                        {item.submitted_by}
                                    </td>
                                    <td className="border-b border-r border-table-border p-3">
                                        <div className="flex gap-2">
                                            <button
                                                type="button"
                                                data-view-submission={item.submission_id}
                                                className="rounded-md bg-primary px-3 py-1 text-primary-foreground focus-visible:ring-2 focus-visible:ring-ring"
                                                onClick={() => openSubmissionDetail(item.submission_id)}
                                            >
                                                View
                                            </button>

                                            {item.can_edit ? (
                                                <button
                                                    type="button"
                                                    className="rounded-md border border-status-warning-foreground px-3 py-1 text-status-warning-foreground focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                                                    onClick={() =>
                                                        onContinueEditing(
                                                            item.submission_id,
                                                        )
                                                    }
                                                >
                                                    {item.status === 'final' ? 'Edit (revise)' : 'Continue Editing'}
                                                </button>
                                            ) : null}

                                            {renderDeleteControl(
                                                item.submission_id,
                                            )}
                                        </div>
                                    </td>
                                </tr>
                            );
                        })}
                    </tbody>
                    </table>
                )}
            </div>

            {!listQuery.isError && <ServerPagination label="Submissions" total={listQuery.currentData?.total ?? 0}
                limit={tableState.limit} offset={tableState.offset} onOffsetChange={tableState.setOffset} onLimitChange={tableState.changeLimit} />}
            </>
            )} />
            )}
        </div>
    );
}