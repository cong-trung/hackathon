import { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { Check, ChevronsUpDown, CopyCheck, Info, X } from 'lucide-react';
import { Link, useLocation } from 'react-router-dom';
import store from '@/app/store';
import { apiSlice } from '@/app/api/apiSlice';
import { authErrorMessage, loginPath, useAuth } from '@/shared/hooks/useAuth';

import {
    AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent,
    AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle,
} from '@/shared/components/ui/alert-dialog';
import { Button } from '@/shared/components/ui/button';
import { Checkbox } from '@/shared/components/ui/checkbox';
import {
    Dialog,
    DialogContent,
    DialogDescription,
    DialogFooter,
    DialogHeader,
    DialogTitle,
} from '@/shared/components/ui/dialog';
import {
    Command,
    CommandEmpty,
    CommandGroup,
    CommandInput,
    CommandItem,
    CommandList,
} from '@/shared/components/ui/command';
import {
    Popover,
    PopoverContent,
    PopoverTrigger,
} from '@/shared/components/ui/popover';
import { scrollbarClassName } from '@/shared/utils/scrollbar';

const API_BASE = '/api';
const MIN_TP_NAME_LENGTH = 7;
const TP_NAME_MIN_LENGTH_MODULE = 'HDMx_Class';
const TP_NAME_PATTERN = /^[A-Za-z0-9%]+$/;
const DATE_MMDDYYYY_PATTERN = /^(0[1-9]|1[0-2])\/(0[1-9]|[12]\d|3[01])\/(\d{4})$/;
const ISO_DATE_PATTERN = /^(\d{4})-(\d{2})-(\d{2})$/;

// The stored answer stays mm/dd/yyyy; the date picker speaks yyyy-mm-dd.
function mmddyyyyToIsoDate(value) {
    const match = DATE_MMDDYYYY_PATTERN.exec(String(value || '').trim());
    return match ? `${match[3]}-${match[1]}-${match[2]}` : '';
}

function isoDateToMmddyyyy(value) {
    const match = ISO_DATE_PATTERN.exec(String(value || '').trim());
    return match ? `${match[2]}/${match[3]}/${match[1]}` : '';
}
const EMAIL_PATTERN = /^[^@\s]+@[^@\s]+\.[^@\s]+$/;
const EMAIL_QUESTION_IDS = new Set(['pdo_owner', 'product_group_email']);
const numberColumn = { width: 48, minWidth: 48, maxWidth: 48, left: 0 };
const labelColumn = { width: 256, minWidth: 256, maxWidth: 256, left: 48 };

// Shared answers expand to every applicable selected module on save. The backend flags
// them with is_general_info; the fallback keeps older payloads working.
const GENERAL_INFO_FALLBACK_IDS = new Set([
    'product_name',
    'product_group_email',
    'product_remark',
    'implementation_stage',
    'expected_completion_date',
    'xvi_tool_type',
    'fab_technology',
    'segment',
    'lts_ball',
    'nsb',
    'nsb_comment',
    'foveros',
    'mcp',
]);

function isGeneralInfoQuestion(question) {
    if (!question) return false;
    if (typeof question.is_general_info === 'boolean') return question.is_general_info;
    return GENERAL_INFO_FALLBACK_IDS.has(question.question_id);
}
const APPLY_TO_ALL_QUESTION_IDS = new Set([
    'prodgroup3', 'backend_test_process_flow', 'package', 'bare_die_lid',
]);

async function requestJson(path, options = {}) {
    const response = await fetch(`${API_BASE}${path}`, {
        ...options,
        headers: {
            'Content-Type': 'application/json',
            ...(options.headers || {}),
        },
    });

    const text = await response.text();

    if (!response.ok) {
        if (response.status === 401 && options.method) {
            store.dispatch(apiSlice.util.invalidateTags(['Auth']));
        }
        const error = new Error(text || response.statusText);
        error.status = response.status;
        try {
            error.detail = JSON.parse(text)?.detail;
        } catch {
            error.detail = undefined;
        }
        throw error;
    }

    if (!text) {
        return {};
    }

    return JSON.parse(text);
}

function getCellKey(questionId, moduleKey) {
    return `${questionId}__${moduleKey}`;
}

// Mirror the backend's splitter for reviewed mail recipients (comma, semicolon or whitespace).
function splitMailAddresses(value) {
    return String(value ?? '')
        .split(/[,;\s]+/)
        .map((entry) => entry.trim())
        .filter(Boolean);
}

function formSnapshot(selectedModules, role, cells) {
    return JSON.stringify({
        selectedModules,
        role,
        cells: Object.fromEntries(Object.entries(cells)
            .filter(([, value]) => String(value || '').trim())
            .sort(([left], [right]) => left.localeCompare(right))),
    });
}

function isQuestionApplicableToModule(question, moduleKey) {
    return Array.isArray(question.applies_to)
        && question.applies_to.some(
            (key) => key.toUpperCase() === moduleKey.toUpperCase(),
        );
}

function getFirstAnswerForQuestion(question, selectedModules, cells) {
    for (const moduleKey of selectedModules) {
        if (!isQuestionApplicableToModule(question, moduleKey)) {
            continue;
        }

        const value = cells[getCellKey(question.question_id, moduleKey)];
        if (value && String(value).trim() !== '') {
            return value;
        }
    }

    return '';
}

function expandMatrixCells(questions, selectedModules, cells) {
    const expanded = { ...cells };

    questions.forEach((question) => {
        const shared = isGeneralInfoQuestion(question);
        if (!shared) {
            return;
        }

        const value = getFirstAnswerForQuestion(question, selectedModules, cells);

        selectedModules.forEach((moduleKey) => {
            if (!isQuestionApplicableToModule(question, moduleKey)) {
                return;
            }

            const cellKey = getCellKey(question.question_id, moduleKey);
            expanded[cellKey] = value;
        });
    });

    return expanded;
}

function canonicalMultiselect(value, options) {
    const parts = String(value || '').split('|').map((part) => part.trim()).filter(Boolean);
    const unique = [...new Map(parts.map((part) => [part.toLowerCase(), part])).values()];
    const known = options.filter((option) => option !== 'Other'
        && unique.some((part) => part.toLowerCase() === option.toLowerCase()));
    const custom = unique.filter((part) => part !== 'Other'
        && !options.some((option) => option.toLowerCase() === part.toLowerCase()));
    return [...known, ...custom].join('|');
}

function OperationInput({ options, value, onChange, label, errorId, invalid, disabled, multiselect = false, operation = false, inputId }) {
    const values = value ? value.split('|') : [];
    const known = values.filter((item) => item !== 'Other' && options.includes(item));
    const unknown = values.filter((item) => item !== 'Other' && !options.includes(item));
    const hasOther = values.includes('Other') || unknown.length > 0;
    const [otherText, setOtherText] = useState(multiselect ? '' : unknown[0] || '');
    const [customError, setCustomError] = useState('');
    const [search, setSearch] = useState('');
    const matches = options.filter((option) => (!multiselect || option !== 'Other') &&
        option.toLowerCase().includes(search.trim().toLowerCase()),
    );

    function toggle(option) {
        if (multiselect) {
            onChange(canonicalMultiselect(values.includes(option)
                ? values.filter((item) => item !== option).join('|')
                : [...values, option].join('|'), options));
            return;
        }
        if (option === 'Other') {
            if (hasOther) {
                setOtherText('');
                onChange(known.join('|'));
            } else {
                onChange([...values, otherText.trim() || 'Other'].join('|'));
            }
            return;
        }

        onChange((values.includes(option)
            ? values.filter((item) => item !== option)
            : [...values, option]).join('|'));
    }

    function changeOther(text) {
        const additional = unknown[0] === otherText.trim() ? unknown.slice(1) : unknown;
        setOtherText(text);
        onChange([...known, text.trim() || 'Other', ...additional].join('|'));
    }

    return (
        <div className="min-w-0 space-y-1">
            <Popover onOpenChange={() => setSearch('')}>
                <PopoverTrigger asChild>
                    <Button
                        type="button"
                        id={inputId}
                        variant="outline"
                        role="combobox"
                        aria-label={label}
                        aria-invalid={invalid || Boolean(customError) || undefined}
                        aria-describedby={[errorId, customError ? `${inputId}-custom-error` : null].filter(Boolean).join(' ') || undefined}
                        disabled={disabled}
                        className="w-full justify-between border-input bg-card font-normal hover:bg-accent"
                    >
                        <span className="truncate">
                            {known.length + unknown.length
                                ? `${known.length + unknown.length} selected`
                                : multiselect ? `Select ${label}` : 'Select operations'}
                        </span>
                        <ChevronsUpDown className="ml-2 size-4 shrink-0 opacity-50" />
                    </Button>
                </PopoverTrigger>
                <PopoverContent className="w-[--radix-popover-trigger-width] p-0" align="start">
                    <Command filter={(option, query) =>
                        option.toLowerCase().includes(query.toLowerCase()) ? 1 : 0
                    }>
                        <CommandInput
                            placeholder={multiselect ? `Search ${label}` : 'Search operations'}
                            value={search}
                            onValueChange={setSearch}
                        />
                        <CommandList>
                            <CommandEmpty>{multiselect ? 'No options found.' : 'No operations found.'}</CommandEmpty>
                            <CommandGroup>
                                {matches.slice(0, 200).map((option) => (
                                    <CommandItem key={option} value={option} onSelect={() => toggle(option)}>
                                        <Checkbox
                                            checked={option === 'Other' ? hasOther : multiselect
                                                ? values.some((item) => item.toLowerCase() === option.toLowerCase())
                                                : values.includes(option)}
                                            tabIndex={-1}
                                            className="pointer-events-none mr-2"
                                        />
                                        {option}
                                    </CommandItem>
                                ))}
                            </CommandGroup>
                            {matches.length > 200 ? (
                                <div className="p-2 text-xs text-muted-foreground">
                                    Refine your search to see more {multiselect ? 'options' : 'operations'}.
                                </div>
                            ) : null}
                        </CommandList>
                    </Command>
                </PopoverContent>
            </Popover>
            {multiselect && options.includes('Other') ? (
                <div className="flex flex-wrap gap-1">
                    <input
                        className="min-w-0 flex-1 rounded border border-input bg-card px-2 py-1 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                        type="text"
                        readOnly={disabled}
                        aria-label={`Other value for ${label}`}
                        aria-invalid={Boolean(customError) || undefined}
                        aria-describedby={customError ? `${inputId}-custom-error` : undefined}
                        placeholder="Other (specify value)"
                        value={otherText}
                        maxLength={101}
                        onChange={(event) => {
                            setOtherText(event.target.value);
                            setCustomError(event.target.value.includes('|') ? 'Other value cannot contain |.'
                                : event.target.value.length > 100 ? 'Other value must be 100 characters or fewer.'
                                    : operation && ['all', 'na', 'multiple', 'other'].includes(event.target.value.trim().toLowerCase())
                                        && !options.some((option) => option !== 'Other' && option.toLowerCase() === event.target.value.trim().toLowerCase())
                                        ? 'This operation value is reserved.' : '');
                        }}
                        onKeyDown={(event) => {
                            if (event.key === 'Enter') { event.preventDefault(); event.currentTarget.nextElementSibling?.click(); }
                        }}
                    />
                    <Button type="button" variant="outline" disabled={disabled || !otherText.trim() || Boolean(customError)}
                        onClick={() => {
                            onChange(canonicalMultiselect([...values, otherText].join('|'), options));
                            setOtherText('');
                        }}>Add</Button>
                    {customError ? <p id={`${inputId}-custom-error`} role="alert" className="w-full text-xs text-destructive">{customError}</p> : null}
                </div>
            ) : hasOther ? (
                <input
                    className="w-full rounded border border-input bg-card px-2 py-1 text-sm"
                    type="text"
                    readOnly={disabled}
                    aria-label={`Specify other operation for ${label}`}
                    aria-invalid={invalid || undefined}
                    aria-describedby={errorId}
                    placeholder="Please specify other operation"
                    value={otherText}
                    onChange={(event) => changeOther(event.target.value.replaceAll('|', ''))}
                    maxLength={100}
                />
            ) : null}
            {values.filter((item) => item && item !== 'Other').length > 0 ? (
                <div className="flex flex-wrap gap-1">
                    {values.map((item, index) => item && item !== 'Other' ? (
                        <span key={`${item}-${index}`} className="inline-flex max-w-full items-center gap-1 rounded border bg-secondary px-1 text-xs text-secondary-foreground">
                            <span className="truncate" title={item}>{item}</span>
                            <button
                                type="button"
                                disabled={disabled}
                                aria-label={`Remove ${item}`}
                                title={`Remove ${item}`}
                                className="focus-visible:ring-2 focus-visible:ring-ring"
                                onClick={() => {
                                    if (!multiselect && item === unknown[0] && hasOther) setOtherText(unknown[1] || '');
                                    const remaining = values.filter((_, itemIndex) => itemIndex !== index).join('|');
                                    onChange(multiselect ? canonicalMultiselect(remaining, options) : remaining);
                                }}
                            >
                                <X className="size-3" />
                            </button>
                        </span>
                    ) : null)}
                </div>
            ) : null}
        </div>
    );
}

export default function PYPCSMatrixSubmission({
    resumeSubmission = null,
    onResumeHandled = () => {},
    modeSwitch,
    onDirtyChange = () => {},
} = {}) {
    const [modules, setModules] = useState([]);
    const [selectedModules, setSelectedModules] = useState([]);
    const [visibleModules, setVisibleModules] = useState([]);
    const [role, setRole] = useState('TI');
    const [questions, setQuestions] = useState([]);
    const [cells, setCells] = useState({});
    const [errors, setErrors] = useState({});
    const [loading, setLoading] = useState(false);
    const [statusMessage, setStatusMessage] = useState('');
    const [statusKind, setStatusKind] = useState('success');
    // Pending mail review before a final submit; null when no review is open.
    const [mailReview, setMailReview] = useState(null);
    const [moduleLoadError, setModuleLoadError] = useState(false);
    const instanceId = useId();
    const [submissionId, setSubmissionId] = useState(null);
    const [previousId, setPreviousId] = useState('');
    const [submissionStatus, setSubmissionStatus] = useState(null);
    const [submissionPermissions, setSubmissionPermissions] = useState(null);
    // Per-module ME review progress while the ticket waits for ME (see /me-review).
    const [meReview, setMeReview] = useState(null);
    const [meReviewSaving, setMeReviewSaving] = useState(false);
    const [targetModule, setTargetModule] = useState(null);
    const [versions, setVersions] = useState({});
    const [conflict, setConflict] = useState(null);
    const [editingDescriptionId, setEditingDescriptionId] = useState(null);
    const [descriptionDrafts, setDescriptionDrafts] = useState({});
    const [modulesOpen, setModulesOpen] = useState(false);
    const [applicableOpen, setApplicableOpen] = useState(false);
    const [pendingRemove, setPendingRemove] = useState(null);
    const [pendingApply, setPendingApply] = useState(null);
    const [editReason, setEditReason] = useState('');
    const [missingIndex, setMissingIndex] = useState(-1);
    const [pulseKey, setPulseKey] = useState(null);
    const baseline = useRef(formSnapshot([], 'TI', {}));
    const originalMECells = useRef([]);
    const tableRef = useRef(null);
    const fieldRefs = useRef(new Map());

    const sortedModules = useMemo(() => {
        return [...modules].sort((a, b) => {
            return Number(a.sort_order || 0) - Number(b.sort_order || 0);
        });
    }, [modules]);
    const selectedModuleDetails = sortedModules.filter((module) =>
        visibleModules.includes(module.module_key),
    );
    const { isAuthenticated, isME, permissions } = useAuth();
    const location = useLocation();
    const locked = !isAuthenticated || (submissionId
        ? !submissionPermissions?.can_edit : !permissions.can_create_product);
    const canEditCell = (question, moduleKey) => !locked && (!isME || (
        question.role === 'ME' && (submissionPermissions?.editable_modules === 'all'
            || submissionPermissions?.editable_modules?.some((key) => key.toLowerCase() === moduleKey.toLowerCase()))));
    const nsbQuestion = questions.find((question) => question.question_id === 'nsb');
    const showNsbReason = nsbQuestion && String(getFirstAnswerForQuestion(
        nsbQuestion, selectedModules, cells,
    )).trim().toUpperCase() === 'Y';
    const sharedQuestions = questions.filter((question) =>
        isGeneralInfoQuestion(question)
        && (question.question_id !== 'nsb_comment' || showNsbReason),
    );
    const tableQuestions = questions.filter((question) =>
        !isGeneralInfoQuestion(question),
    );
    const generalInfoIds = new Set(questions.filter(isGeneralInfoQuestion)
        .map((question) => question.question_id));
    const expanded = expandMatrixCells(questions, selectedModules, cells);
    const isRequired = (question, moduleKey) =>
        selectedModules.includes(moduleKey)
        && isQuestionApplicableToModule(question, moduleKey)
        && (role === 'ALL' || question.role === role)
        && (question.required || (question.question_id === 'nsb_comment'
            && String(expanded[getCellKey('nsb', moduleKey)] || '')
                .trim().toUpperCase() === 'Y'));
    const missingKeys = [
        ...sharedQuestions.flatMap((question) => selectedModules
            .filter((key) => isRequired(question, key)
                && !String(expanded[getCellKey(question.question_id, key)] || '').trim())
            .map((key) => getCellKey(question.question_id, key))),
        ...tableQuestions.flatMap((question) => sortedModules
            .filter((module) => isRequired(question, module.module_key)
                && !String(expanded[getCellKey(question.question_id, module.module_key)] || '').trim())
            .map((module) => getCellKey(question.question_id, module.module_key))),
    ];
    const hiddenApplicable = selectedModules.filter((key) => !visibleModules.includes(key));
    const meMissingByModule = Object.fromEntries(selectedModules.map((moduleKey) => [moduleKey,
        questions.filter((question) => question.role === 'ME' && question.required
            && isQuestionApplicableToModule(question, moduleKey)
            && !String(expanded[getCellKey(question.question_id, moduleKey)] || '').trim()).length]));
    const currentSnapshot = formSnapshot(selectedModules, role, cells);
    const isDirty = currentSnapshot !== baseline.current;
    const reviewScope = submissionPermissions?.me_review_modules;
    const myReviewModules = (meReview?.modules || []).filter((module) => module.owners?.length
        && (reviewScope === 'all' || (Array.isArray(reviewScope)
            && reviewScope.some((key) => key.toLowerCase() === module.module_key.toLowerCase()))));
    const myReviewDone = myReviewModules.length > 0 && myReviewModules.every((module) => module.reviewed);

    useEffect(() => {
        if (baseline.current !== null) {
            onDirtyChange(currentSnapshot !== baseline.current);
        }
    }, [currentSnapshot, onDirtyChange]);

    useEffect(() => () => onDirtyChange(false), [onDirtyChange]);

    useEffect(() => {
        if (!targetModule || !questions.length || !visibleModules.some((key) => key.toLowerCase() === targetModule.toLowerCase())) return;
        const frame = requestAnimationFrame(() => {
            const heading = [...(tableRef.current?.querySelectorAll('[data-module-key]') || [])]
                .find((element) => element.dataset.moduleKey.toLowerCase() === targetModule.toLowerCase());
            heading?.scrollIntoView({ block: 'nearest', inline: 'center' });
            heading?.focus({ preventScroll: true });
            setTargetModule(null);
        });
        return () => cancelAnimationFrame(frame);
    }, [targetModule, questions.length, visibleModules]);

    function nextMissing() {
        if (!missingKeys.length) return;
        const next = (missingIndex + 1) % missingKeys.length;
        const key = missingKeys[next];
        const moduleKey = key.slice(key.lastIndexOf('__') + 2);
        setMissingIndex(next);
        if (!generalInfoIds.has(key.split('__')[0])) {
            setVisibleModules((previous) => [...new Set([...previous, moduleKey])]);
        }
        requestAnimationFrame(() => requestAnimationFrame(() => {
            const target = fieldRefs.current.get(key);
            target?.scrollIntoView({ behavior: 'smooth', block: 'center', inline: 'center' });
            target?.querySelector('input, select, textarea, button')?.focus();
            setPulseKey(key);
        }));
    }

    function focusCellError(cellKey) {
        if (!cellKey) return;
        const moduleKey = cellKey.slice(cellKey.lastIndexOf('__') + 2);
        setVisibleModules((previous) => [...new Set([...previous, moduleKey])]);
        requestAnimationFrame(() => requestAnimationFrame(() => {
            const target = fieldRefs.current.get(cellKey);
            target?.scrollIntoView({ block: 'center', inline: 'nearest' });
            target?.querySelector('input, select, textarea, button')?.focus();
        }));
    }

    useEffect(() => {
        if (!pulseKey) return undefined;
        const timer = setTimeout(() => setPulseKey(null), 1200);
        return () => clearTimeout(timer);
    }, [pulseKey]);

    function backendRole(currentRole) {
        return currentRole === 'ALL' ? null : currentRole;
    }

    function resetForm() {
        setSelectedModules([]);
        setVisibleModules([]);
        setRole('TI');
        originalMECells.current = [];
        setSubmissionPermissions(null);
        setMeReview(null);
        setTargetModule(null);
        setQuestions([]);
        setCells({});
        setErrors({});
        setSubmissionId(null);
        setPreviousId('');
        setSubmissionStatus(null);
        setVersions({});
        setConflict(null);
        setStatusMessage('');
        setPendingApply(null);
        setEditReason('');
        baseline.current = formSnapshot([], 'TI', {});
    }

    const loadModules = useCallback(async () => {
        setLoading(true);
        setModuleLoadError(false);
        setStatusMessage('');

        try {
            const result = await requestJson('/pypcs/modules');
            setModules(result.items || []);
            const availableModules = (result.items || [])
                .filter((module) => module.enabled_default)
                .map((module) => module.module_key);
            if (availableModules.length) {
                const preview = await requestJson('/pypcs/visible-questions', {
                    method: 'POST',
                    body: JSON.stringify({
                        selected_modules: availableModules,
                        role: 'TI',
                    }),
                });
                setQuestions((previous) => previous.length ? previous : preview.items || []);
            }
        } catch (error) {
            setStatusKind('error');
            setModuleLoadError(true);
            setStatusMessage(`Failed to load modules: ${error.message}`);
        } finally {
            setLoading(false);
        }
    }, []);

    useEffect(() => {
        loadModules();
    }, [loadModules]);

    async function refreshQuestions(nextSelectedModules) {
        if (nextSelectedModules.length === 0) {
            setCells({});
            setErrors({});
            if (!modules.some((module) => module.enabled_default)) {
                setQuestions([]);
                return true;
            }
        }

        setLoading(true);
        setStatusMessage('');

        try {
            const result = await requestJson('/pypcs/visible-questions', {
                method: 'POST',
                body: JSON.stringify({
                    selected_modules: nextSelectedModules.length
                        ? nextSelectedModules
                        : modules.filter((module) => module.enabled_default)
                            .map((module) => module.module_key),
                    role: null,
                }),
            });

            setQuestions(result.items || []);
            setCells((previousCells) => expandMatrixCells(
                result.items || [], nextSelectedModules, previousCells,
            ));
            setErrors({});
            return true;
        } catch (error) {
            setStatusKind('error');
            setStatusMessage(`Failed to load matrix: ${error.message}`);
            return false;
        } finally {
            setLoading(false);
        }
    }

    useEffect(() => {
        if (!resumeSubmission) {
            return;
        }

        const sub = resumeSubmission.submission || {};
        const nextModules = sub.selected_modules || [];
        const nextRole = isME ? 'ME' : sub.role ? sub.role.toUpperCase() : 'ALL';

        const nextCells = {};
        (resumeSubmission.cells || []).forEach((cell) => {
            nextCells[getCellKey(cell.question_id, cell.module_key)] =
                cell.answer || '';
        });
        originalMECells.current = (resumeSubmission.cells || []).filter((cell) => cell.role === 'ME');

        setSelectedModules(nextModules);
        setVisibleModules(nextModules);
        setRole(nextRole);
        setCells(nextCells);
        baseline.current = formSnapshot(nextModules, nextRole, nextCells);
        setEditReason('');
        setErrors({});
        setSubmissionId(sub.submission_id || null);
        setPreviousId(sub.previous_id || '');
        setSubmissionStatus(sub.status || 'final');
        setSubmissionPermissions(resumeSubmission.permissions || null);
        setMeReview(resumeSubmission.me_review || null);
        setTargetModule(new URLSearchParams(location.search).get('module'));
        setVersions(sub.versions || {});
        setConflict(null);
        setStatusMessage('');

        refreshQuestions(nextModules, nextRole);
        onResumeHandled();
        // eslint-disable-next-line react-hooks/exhaustive-deps
    }, [resumeSubmission]);

    async function changeApplicable(moduleKey, removing = false) {
        const next = removing
            ? selectedModules.filter((key) => key !== moduleKey)
            : [...selectedModules, moduleKey];
        if (removing) {
            setCells((previous) => Object.fromEntries(Object.entries(previous)
                .filter(([key]) => !key.endsWith(`__${moduleKey}`))));
            setErrors((previous) => Object.fromEntries(Object.entries(previous)
                .filter(([key]) => !key.endsWith(`__${moduleKey}`))));
        } else {
            setVisibleModules((previous) => [...new Set([...previous, moduleKey])]);
        }
        setSelectedModules(next);
        setPendingRemove(null);
        await refreshQuestions(next);
    }

    function handleModuleToggle(moduleKey) {
        if (!selectedModules.includes(moduleKey)) {
            changeApplicable(moduleKey);
            return;
        }
        const count = Object.entries(cells).filter(([key, value]) =>
            key.endsWith(`__${moduleKey}`) && String(value || '').trim()).length;
        if (count) setPendingRemove({ moduleKey, count });
        else changeApplicable(moduleKey, true);
    }

    async function handleRoleChange(nextRole) {
        setRole(nextRole);
        await refreshQuestions(selectedModules, nextRole);
    }

    function handleCellChange(questionId, moduleKey, value) {
        const cellKey = getCellKey(questionId, moduleKey);
        setCells((previousCells) => ({ ...previousCells, [cellKey]: value }));

        setErrors((previousErrors) => {
            const nextErrors = { ...previousErrors };
            delete nextErrors[cellKey];

            return nextErrors;
        });
    }

    function handleSharedFieldChange(question, value) {
        const clearReason = question.question_id === 'nsb' && value.trim().toUpperCase() !== 'Y';
        setCells((previousCells) => {
            const nextCells = { ...previousCells };

            selectedModules.forEach((moduleKey) => {
                if (!isQuestionApplicableToModule(question, moduleKey)) {
                    return;
                }

                nextCells[getCellKey(question.question_id, moduleKey)] = value;
            });

            if (clearReason) {
                Object.keys(nextCells).forEach((cellKey) => {
                    if (cellKey.startsWith('nsb_comment__')) nextCells[cellKey] = '';
                });
            }

            return nextCells;
        });

        setErrors((previousErrors) => {
            const nextErrors = { ...previousErrors };

            selectedModules.forEach((moduleKey) => {
                delete nextErrors[getCellKey(question.question_id, moduleKey)];
            });

            if (clearReason) {
                Object.keys(nextErrors).forEach((cellKey) => {
                    if (cellKey.startsWith('nsb_comment__')) delete nextErrors[cellKey];
                });
            }

            return nextErrors;
        });
    }

    function applyTargets(question) {
        const applicable = selectedModuleDetails.filter((module) =>
            isQuestionApplicableToModule(question, module.module_key)
            && (role === 'ALL' || question.role === role)
            && (question.question_id !== 'backend_test_process_flow'
                || module.module_key.toUpperCase().startsWith('HDMX')),
        );
        const source = applicable.find((module) =>
            String(cells[getCellKey(question.question_id, module.module_key)] || '').trim(),
        );
        return { source, targets: source
            ? applicable.filter((module) => module.module_key !== source.module_key)
            : [] };
    }

    function commitApply(question, source, targets) {
        const value = cells[getCellKey(question.question_id, source.module_key)];
        setCells((previous) => {
            const next = { ...previous };
            targets.forEach((module) => {
                next[getCellKey(question.question_id, module.module_key)] = value;
            });
            return next;
        });
        setErrors((previous) => {
            const next = { ...previous };
            targets.forEach((module) => {
                delete next[getCellKey(question.question_id, module.module_key)];
            });
            delete next[getCellKey(question.question_id, source.module_key)];
            return next;
        });
        setStatusKind('success');
        setStatusMessage(`${question.display_label || question.header || question.question_id} applied to ${targets.length} modules`);
        setPendingApply(null);
    }

    function handleApply(question) {
        const { source, targets } = applyTargets(question);
        if (!source || !targets.length) return;
        const value = cells[getCellKey(question.question_id, source.module_key)];
        const overwriteCount = targets.filter((module) => {
            const existing = cells[getCellKey(question.question_id, module.module_key)];
            return String(existing || '').trim() && existing !== value;
        }).length;
        if (overwriteCount) {
            setPendingApply({ question, source, targets, overwriteCount });
        } else {
            commitApply(question, source, targets);
        }
    }

    function startEditingDescription(question) {
        setDescriptionDrafts((previous) => ({
            ...previous,
            [question.question_id]: question.description || '',
        }));
        setEditingDescriptionId(question.question_id);
    }

    async function handleSaveDescription(questionId) {
        const nextDescription = descriptionDrafts[questionId] ?? '';

        setLoading(true);
        setStatusMessage('');

        try {
            await requestJson(`/pypcs/questions/${questionId}`, {
                method: 'PATCH',
                body: JSON.stringify({ description: nextDescription }),
            });

            setQuestions((previousQuestions) =>
                previousQuestions.map((question) =>
                    question.question_id === questionId
                        ? { ...question, description: nextDescription }
                        : question,
                ),
            );
            setEditingDescriptionId(null);
        } catch (error) {
            setStatusKind('error');
            setStatusMessage(error.status === 401 || error.status === 403
                ? authErrorMessage(error) : `Failed to save description: ${error.message}`);
        } finally {
            setLoading(false);
        }
    }

    function validateTpNames() {
        const nextErrors = {};

        questions.forEach((question) => {
            if (question.question_id !== 'tp_name') {
                return;
            }

            selectedModules.forEach((moduleKey) => {
                if (!isQuestionApplicableToModule(question, moduleKey)) {
                    return;
                }
                if ((role !== 'ALL' && question.role !== role) || !canEditCell(question, moduleKey)) {
                    return;
                }

                const cellKey = getCellKey(question.question_id, moduleKey);
                const value = String(cells[cellKey] || '').trim();
                if (!value) {
                    return;
                }

                const problems = [];
                if (!TP_NAME_PATTERN.test(value)) {
                    problems.push("TP name may only contain letters, numbers, and '%'");
                }
                if (moduleKey.toLowerCase() === TP_NAME_MIN_LENGTH_MODULE.toLowerCase()
                    && value.length < MIN_TP_NAME_LENGTH) {
                    problems.push(
                        `TP name for ${TP_NAME_MIN_LENGTH_MODULE} must be at least ${MIN_TP_NAME_LENGTH} characters`,
                    );
                }
                if (problems.length) {
                    nextErrors[cellKey] = problems.join('. ');
                }
            });
        });

        return nextErrors;
    }

    function isValidMmDdYyyy(value) {
        if (!DATE_MMDDYYYY_PATTERN.test(value)) return false;
        const [month, day, year] = value.split('/').map(Number);
        const parsed = new Date(Date.UTC(year, month - 1, day));
        return parsed.getUTCFullYear() === year
            && parsed.getUTCMonth() === month - 1
            && parsed.getUTCDate() === day;
    }

    function validateGeneralInfoValues(nextStatus) {
        const nextErrors = {};
        const dateQuestion = questions.find((question) => question.question_id === 'expected_completion_date');
        const stageQuestion = questions.find((question) => question.question_id === 'implementation_stage');
        const stageOptions = stageQuestion?.options || [];

        const editableHere = (question, moduleKey) =>
            isQuestionApplicableToModule(question, moduleKey)
            && (role === 'ALL' || question.role === role)
            && canEditCell(question, moduleKey);

        selectedModules.forEach((moduleKey) => {
            if (dateQuestion && editableHere(dateQuestion, moduleKey)) {
                const cellKey = getCellKey(dateQuestion.question_id, moduleKey);
                const value = String(cells[cellKey] || '').trim();
                if (value && !isValidMmDdYyyy(value)) {
                    nextErrors[cellKey] =
                        'Expected completion date must be a valid date in mm/dd/yyyy format';
                }
            }

            if (nextStatus !== 'draft' && stageQuestion && editableHere(stageQuestion, moduleKey)) {
                const cellKey = getCellKey(stageQuestion.question_id, moduleKey);
                const value = String(cells[cellKey] || '').trim();
                if (value && stageOptions.length && !stageOptions.includes(value)) {
                    nextErrors[cellKey] =
                        `Implementation stage must be one of: ${stageOptions.join(', ')}`;
                }
            }
        });

        return nextErrors;
    }

    function validateMatrix() {
        const nextErrors = {};
        questions.forEach((question) => {
            selectedModules.forEach((moduleKey) => {
                const cellKey = getCellKey(question.question_id, moduleKey);
                if (isRequired(question, moduleKey) && !String(expanded[cellKey] || '').trim()) {
                    nextErrors[cellKey] = `${question.display_label || question.header || question.question_id} is required`;
                }
            });
        });

        return nextErrors;
    }

    function validateOperations(requireAll) {
        const nextErrors = {};
        const question = questions.find((item) => item.question_id === 'operation');
        if (!question) return nextErrors;

        selectedModules.forEach((moduleKey) => {
            if (!isQuestionApplicableToModule(question, moduleKey)) return;
            const cellKey = getCellKey('operation', moduleKey);
            const answer = cells[cellKey] || '';
            const options = question.options_by_module?.[moduleKey] || question.options || [];
            const parts = answer ? answer.split('|') : [];

            if (!parts.length) {
                if (requireAll && question.required) nextErrors[cellKey] = 'Operation is required';
            } else if (parts.some((part) => {
                const trimmed = part.trim();
                return !trimmed || trimmed === 'Other' || (trimmed !== part)
                    || (!options.includes(trimmed)
                        && (!options.includes('Other') || trimmed.length > 100
                            || ['all', 'na', 'multiple', 'other'].includes(trimmed.toLowerCase())));
            })) {
                nextErrors[cellKey] = 'Select valid operations or specify Other (max 100 characters, no |).';
            }
        });
        return nextErrors;
    }

    function validateMultiselects(requireAll) {
        const nextErrors = {};
        questions.filter((question) => question.field_type === 'multiselect').forEach((question) => {
            selectedModules.forEach((moduleKey) => {
                if (!isQuestionApplicableToModule(question, moduleKey)) return;
                const cellKey = getCellKey(question.question_id, moduleKey);
                const value = String(cells[cellKey] || '');
                const parts = value.split('|');
                if (!value.trim()) {
                    if (requireAll && isRequired(question, moduleKey)) {
                        nextErrors[cellKey] = `${question.display_label || question.question_id} is required`;
                    }
                } else if (parts.some((part) => !part.trim() || part.trim() === 'Other'
                    || (part.trim().length > 100 && !question.options?.includes(part.trim()))
                    || (!question.options?.includes('Other') && !question.options?.includes(part.trim())))) {
                    nextErrors[cellKey] = 'Select valid options or specify Other (max 100 characters, no |).';
                }
            });
        });
        return nextErrors;
    }

    function validateEmails(requireGroupEmail) {
        const nextErrors = {};
        questions.filter((question) => EMAIL_QUESTION_IDS.has(question.question_id)).forEach((question) => {
            selectedModules.forEach((moduleKey) => {
                if (!isQuestionApplicableToModule(question, moduleKey)) return;
                const key = getCellKey(question.question_id, moduleKey);
                const addresses = String(expanded[key] || '').split(/[,;\n]+/)
                    .map((address) => address.trim()).filter(Boolean);
                const invalidAddress = addresses.find((address) => !EMAIL_PATTERN.test(address));
                if (invalidAddress) {
                    nextErrors[key] = `Invalid email: ${invalidAddress}`;
                } else if (new Set(addresses.map((address) => address.toLowerCase())).size > 10) {
                    nextErrors[key] = 'Too many email addresses (max 10).';
                } else if (requireGroupEmail && question.question_id === 'product_group_email'
                    && isRequired(question, moduleKey) && !addresses.length) {
                    nextErrors[key] = 'At least one valid address is required.';
                }
            });
        });
        return nextErrors;
    }

    function collectSubmittedCells() {
        const submittedCells = [];
        const expandedCells = expandMatrixCells(questions, selectedModules, cells);

        questions.forEach((question) => {
            selectedModules.forEach((moduleKey) => {
                if (!isQuestionApplicableToModule(question, moduleKey)) {
                    return;
                }

                if ((role !== 'ALL' && question.role !== role) || (isME && !canEditCell(question, moduleKey))) {
                    return;
                }

                const cellKey = getCellKey(question.question_id, moduleKey);
                const answer = expandedCells[cellKey] || '';

                if (!answer || String(answer).trim() === '') {
                    return;
                }

                submittedCells.push({
                    question_id: question.question_id,
                    module_key: moduleKey,
                    answer,
                });
            });
        });

        if (isME) {
            originalMECells.current.filter((cell) => !canEditCell({ role: 'ME' }, cell.module_key))
                .forEach((cell) => submittedCells.push({ question_id: cell.question_id,
                    module_key: cell.module_key, answer: cell.answer }));
        }

        return submittedCells;
    }

    function showSaveError(error) {
        let detail = error.detail;

        if (detail === undefined) {
            try {
                detail = JSON.parse(error.message)?.detail;
            } catch {
                detail = error.message;
            }
        }

        if (error.status === 422 && ['invalid_multiselect_value', 'other_value_required'].includes(detail?.code)) {
            const message = `${detail.message || 'Select valid ProdGroup3 values.'}${detail.invalid_values?.length
                ? ` Invalid values: ${detail.invalid_values.join(', ')}` : ''}`;
            const questionId = detail.field || 'prodgroup3';
            const question = questions.find((item) => item.question_id === questionId);
            const applicable = selectedModules.filter((moduleKey) => question
                && isQuestionApplicableToModule(question, moduleKey));
            setErrors(Object.fromEntries(applicable.map((moduleKey) =>
                [getCellKey(questionId, moduleKey), message])));
            setStatusMessage(message);
            focusCellError(applicable.length ? getCellKey(questionId, applicable[0]) : null);
            return;
        }

        if (error.status === 422 && typeof detail?.field === 'string'
            && typeof detail.message === 'string' && !detail.code) {
            const question = questions.find((item) => item.question_id === detail.field);
            if (question) {
                const message = detail.message.replaceAll('&lt;', '<').replaceAll('&gt;', '>');
                const applicable = selectedModules.filter((moduleKey) =>
                    isQuestionApplicableToModule(question, moduleKey));
                setErrors(Object.fromEntries(applicable.map((moduleKey) =>
                    [getCellKey(detail.field, moduleKey), message])));
                setStatusMessage(message);
                focusCellError(applicable.length ? getCellKey(detail.field, applicable[0]) : null);
                return;
            }
        }

        if (detail?.code === 'forbidden_fields') {
            setStatusMessage(`${authErrorMessage(error)}${detail.fields?.length ? ` Fields: ${detail.fields.join(', ')}` : ''}`);
            return;
        }
        const missing = Array.isArray(detail?.missing_required)
            ? detail.missing_required : [];
        const invalid = Array.isArray(detail?.invalid_cells)
            ? detail.invalid_cells : [];

        if (missing.length || invalid.length) {
            const grouped = new Map();
            const cellErrors = {};

            [...missing, ...invalid].forEach((item) => {
                const module = modules.find(
                    (entry) => entry.module_key.toUpperCase()
                        === String(item.module_key).toUpperCase(),
                );
                const moduleKey = module?.module_key || item.module_key;
                const question = questions.find(
                    (entry) => entry.question_id === item.question_id,
                );
                const label = item.display_label || question?.display_label
                    || question?.header || item.question_id;
                const moduleLabel = module?.module_label || moduleKey;
                const cellKey = getCellKey(item.question_id, moduleKey);

                cellErrors[cellKey] = missing.includes(item)
                    ? `${label} is required`
                    : (typeof item.message === 'string' && item.message)
                        ? item.message
                        : typeof detail.message === 'string'
                            ? detail.message : `${label} is invalid`;
                grouped.set(moduleLabel, [...(grouped.get(moduleLabel) || []), `${item.role || question?.role || 'Unknown'}: ${label}`]);
            });

            setErrors(cellErrors);
            setStatusMessage(
                <>
                    {missing.length
                        ? `Submit failed - ${missing.length} required cells are missing:`
                        : typeof detail.message === 'string'
                            ? detail.message : 'Matrix save failed. Please fix invalid cells.'}
                    <ul className="list-disc pl-5">
                        {[...grouped].map(([moduleLabel, labels]) => (
                            <li key={moduleLabel}>
                                {moduleLabel}: {labels.join(', ')}
                            </li>
                        ))}
                    </ul>
                </>,
            );
            return;
        }

        setStatusMessage(
            `Matrix save failed: ${typeof detail === 'string' && detail
                && !detail.startsWith('<') && !detail.startsWith('{')
                ? detail === 'Failed to fetch'
                    ? 'Unable to reach the server. Please try again.'
                    : detail
                : typeof detail?.message === 'string'
                    ? detail.message : 'Please try again.'}`,
        );
    }

    // Validate the matrix and build the save payload; shows the errors and returns null when invalid.
    function buildMatrixPayload(nextStatus) {
        const tpNameErrors = validateTpNames();
        const requiredErrors =
            nextStatus === 'final' ? validateMatrix() : {};
        const emailErrors = validateEmails(nextStatus === 'final');
        const generalInfoErrors = validateGeneralInfoValues(nextStatus);
        const nextErrors = { ...requiredErrors, ...validateOperations(nextStatus === 'final'),
            ...validateMultiselects(nextStatus === 'final'), ...tpNameErrors, ...emailErrors,
            ...generalInfoErrors };

        if (Object.keys(nextErrors).length > 0) {
            setErrors(nextErrors);
            setStatusKind('error');
            setStatusMessage(
                Object.keys(tpNameErrors).length > 0 || Object.keys(emailErrors).length > 0
                    || Object.keys(generalInfoErrors).length > 0
                    ? 'Please fix invalid matrix cells.'
                    : 'Please complete required matrix cells.',
            );
            focusCellError(Object.keys(nextErrors)[0]);
            return null;
        }

        const expandedCells = expandMatrixCells(questions, selectedModules, cells);
        const hasProductName = isME || selectedModules.some((moduleKey) => {
            const value = expandedCells[getCellKey('product_name', moduleKey)];
            return value && String(value).trim() !== '';
        });

        if (!hasProductName) {
            setStatusKind('error');
            setStatusMessage(
                'Product Name is required, even for drafts (switch to TI '
                    + 'or View All role to enter it).',
            );
            return null;
        }

        const submittedCells = collectSubmittedCells();

        const findAnswer = (questionId) => {
            const matchedCell = submittedCells.find(
                (cell) => cell.question_id === questionId,
            );

            return matchedCell?.answer || '';
        };

        return {
            selected_modules: selectedModules,
            role: isME ? 'ME' : backendRole(role),
            product_name: isME ? '' : findAnswer('product_name'),
            prodgroup3: isME ? '' : findAnswer('prodgroup3'),
            operation: isME ? '' : findAnswer('operation'),
            cells: submittedCells,
            submission_id: submissionId,
            status: nextStatus,
            ...(submissionStatus === 'final' ? { edit_reason: editReason } : {}),
            ...(submissionId && versions[isME ? 'ME' : role]
                ? { expected_version: versions[isME ? 'ME' : role] } : {}),
        };
    }

    // Post a built payload and fold the response back into the form.
    async function postMatrixPayload(payload, { onError } = {}) {
        const nextStatus = payload.status;
        setLoading(true);
        setStatusMessage('');

        try {
            const result = await requestJson('/pypcs/matrix-submission', {
                method: 'POST',
                body: JSON.stringify(payload),
            });
            store.dispatch(apiSlice.util.invalidateTags(['PYPCSSubmissions', 'ProductActionMatrix']));

            setSubmissionId(result.submission_id || null);
            setPreviousId(result.previous_id || '');
            setSubmissionStatus(result.status || nextStatus);
            setVersions(result.versions || {});
            baseline.current = currentSnapshot;
            onDirtyChange(false);
            setEditReason('');
            setStatusKind('success');
            const revisionNote = result.previous_id ? ` (revision of ${result.previous_id})` : '';
            setStatusMessage(
                isME ? `Saved. ID: ${result.submission_id || 'N/A'}${revisionNote}`
                    : nextStatus === 'draft' ? `Saved as draft. ID: ${result.submission_id || 'N/A'}${revisionNote}`
                        : `Matrix submitted successfully. ID: ${result.submission_id || 'N/A'}${revisionNote}`,
            );
            refreshReviewState(result.submission_id);
            return result.submission_id || null;
        } catch (error) {
            setStatusKind('error');
            if (error.status === 401 || error.status === 403) {
                if (error.detail?.code === 'forbidden_fields') showSaveError(error);
                else setStatusMessage(authErrorMessage(error));
            } else if (error.status === 409 && error.detail?.code === 'conflict') {
                setConflict(error.detail);
            } else {
                showSaveError(error);
            }
            if (onError) onError(error);
            return null;
        } finally {
            setLoading(false);
        }
    }

    // Save the matrix. `mail` carries the reviewed notification lists for a final submit.
    async function saveMatrix(nextStatus, mail, options = {}) {
        if (locked) return null;
        const payload = buildMatrixPayload(nextStatus);
        if (!payload) return null;
        return postMatrixPayload(mail ? { ...payload, ...mail } : payload, options);
    }

    async function reloadLatest() {
        setLoading(true);
        try {
            const detail = await requestJson(`/pypcs/submissions/${submissionId}`);
            const sub = detail.submission;
            setPreviousId(sub.previous_id || '');
            const nextModules = sub.selected_modules || [];
            const nextRole = isME ? 'ME' : sub.role ? sub.role.toUpperCase() : 'ALL';
            const nextCells = {};
            (detail.cells || []).forEach((cell) => {
                nextCells[getCellKey(cell.question_id, cell.module_key)] = cell.answer || '';
            });
            if (!await refreshQuestions(nextModules, nextRole)) return;
            setSelectedModules(nextModules);
            setVisibleModules(nextModules);
            setRole(nextRole);
            setSubmissionStatus(sub.status || 'final');
            setSubmissionPermissions(detail.permissions || null);
            setMeReview(detail.me_review || null);
            originalMECells.current = (detail.cells || []).filter((cell) => cell.role === 'ME');
            setVersions(sub.versions || {});
            setCells(nextCells);
            baseline.current = formSnapshot(nextModules, nextRole, nextCells);
            onDirtyChange(false);
            setEditReason('');
            setErrors({});
            setConflict(null);
            setStatusMessage('');
        } catch (error) {
            setStatusKind('error');
            setStatusMessage(`Failed to reload submission: ${error.message}`);
        } finally {
            setLoading(false);
        }
    }

    async function handleSaveDraft() {
        await saveMatrix(isME ? submissionStatus : 'draft');
    }

    async function handleDuplicateTicket() {
        if (isME || !submissionId || submissionStatus !== 'draft' || locked || loading) return;

        const savedId = currentSnapshot !== baseline.current
            ? await saveMatrix('draft')
            : submissionId;

        if (!savedId) return;

        setLoading(true);
        setStatusMessage('');

        try {
            const result = await requestJson(
                `/pypcs/submissions/${encodeURIComponent(savedId)}/duplicate`,
                { method: 'POST' },
            );
            store.dispatch(apiSlice.util.invalidateTags(['PYPCSSubmissions', 'ProductActionMatrix']));

            setSubmissionId(result.submission_id || null);
            setPreviousId('');
            setSubmissionStatus(result.status || 'draft');
            setVersions(result.versions || {});
            baseline.current = currentSnapshot;
            onDirtyChange(false);
            setConflict(null);
            setEditReason('');
            setStatusKind('success');
            setStatusMessage(`Duplicated. You are now editing the new draft. ID: ${result.submission_id || 'N/A'}`);
        } catch (error) {
            setStatusKind('error');
            if (error.status === 401 || error.status === 403) {
                setStatusMessage(authErrorMessage(error));
            } else if (error.status === 409 && error.detail?.code === 'not_draft') {
                setStatusMessage(error.detail?.message || 'Only saved draft tickets can be duplicated.');
            } else {
                setStatusMessage(`Failed to duplicate ticket: ${error.message}`);
            }
        } finally {
            setLoading(false);
        }
    }

    async function handleSubmitTI() {
        await saveMatrix('waiting_me');
    }

    // Saves can move the ticket in or out of waiting_me or drop reviews (owner change), so
    // refresh the review summary and permissions after each save. Failures keep the old state.
    async function refreshReviewState(id) {
        if (!id) return;
        try {
            const detail = await requestJson(`/pypcs/submissions/${encodeURIComponent(id)}`);
            setMeReview(detail.me_review || null);
            setSubmissionPermissions(detail.permissions || null);
        } catch {
            // The save already succeeded; the panel refreshes on the next load.
        }
    }

    async function handleMeReview(reviewed) {
        if (!submissionId || meReviewSaving) return;
        setMeReviewSaving(true);
        setStatusMessage('');
        try {
            const result = await requestJson(
                `/pypcs/submissions/${encodeURIComponent(submissionId)}/me-review`,
                { method: 'POST', body: JSON.stringify({ reviewed }) },
            );
            setMeReview(result.me_review || null);
            store.dispatch(apiSlice.util.invalidateTags(['PYPCSSubmissions']));
            setStatusKind('success');
            setStatusMessage(!reviewed ? 'Review reopened.'
                : result.me_review?.complete ? 'Review done. All MEs have reviewed; TI has been notified to submit final.'
                    : 'Review done. Waiting for the other ME owners.');
        } catch (error) {
            setStatusKind('error');
            if (Array.isArray(error.detail?.missing_required)) {
                showSaveError(error);
            } else if (error.detail?.message) {
                setStatusMessage(error.detail.message);
            } else if (error.status === 401 || error.status === 403) {
                setStatusMessage(authErrorMessage(error));
            } else {
                setStatusMessage(`Failed to update the ME review: ${error.message}`);
            }
        } finally {
            setMeReviewSaving(false);
        }
    }

    async function handleSubmitFinal() {
        if (locked || loading || conflict) return;
        const payload = buildMatrixPayload('final');
        if (!payload) return;

        setMailReview({
            loading: true, saving: false, error: '',
            subject: '', bodyHtml: '', bodyText: '', bcc: [], toDraft: '', ccDraft: '',
        });
        try {
            const preview = await requestJson('/pypcs/matrix-submission/mail-preview', {
                method: 'POST',
                body: JSON.stringify({
                    selected_modules: payload.selected_modules,
                    cells: payload.cells,
                    submission_id: payload.submission_id || null,
                    product_name: payload.product_name,
                    prodgroup3: payload.prodgroup3,
                }),
            });
            setMailReview({
                loading: false, saving: false, error: '',
                subject: preview.subject || '',
                bodyHtml: preview.body_html || '',
                bodyText: preview.body_text || '',
                bcc: preview.bcc || [],
                toDraft: (preview.to || []).join(', '),
                ccDraft: (preview.cc || []).join(', '),
            });
        } catch (error) {
            setMailReview(null);
            showSaveError(error);
        }
    }

    // The mail must be reviewed before it can be sent; closing the dialog cancels the submit.
    async function confirmMailReview() {
        if (!mailReview || mailReview.saving) return;
        const mailTo = splitMailAddresses(mailReview.toDraft);
        const mailCc = splitMailAddresses(mailReview.ccDraft);
        if (!mailTo.length) {
            setMailReview((current) => ({ ...current, error: 'Keep at least one recipient.' }));
            return;
        }
        setMailReview((current) => ({ ...current, saving: true, error: '' }));
        const savedId = await saveMatrix(
            'final',
            { mail_reviewed: true, mail_to: mailTo, mail_cc: mailCc },
            {
                onError: (error) => {
                    const field = error?.detail?.field;
                    const isMailField = error?.status === 422 && (field === 'mail_to' || field === 'mail_cc');
                    setMailReview((current) => current && {
                        ...current,
                        saving: false,
                        error: isMailField
                            ? (error.detail?.message || `Check the ${field === 'mail_to' ? 'To' : 'Cc'} addresses.`)
                            : (current.error || 'Could not submit. See the message on the form.'),
                    });
                },
            },
        );
        if (savedId) setMailReview(null);
    }

    function renderFieldInput(question, value, onChange, label, errorId, inputKey, disabled = false, inputId, compact = false) {
        const options = question.options || [];
        const fieldSize = compact ? 'px-1.5 py-0.5 text-xs' : 'px-2 py-1 text-sm';
        const fieldClass = `w-full rounded border border-input bg-card ${fieldSize}`;
        const invalid = Boolean(errorId);
        const emailField = EMAIL_QUESTION_IDS.has(question.question_id);
        const dateField = question.field_type === 'date'
            || question.question_id === 'expected_completion_date';
        const hintId = emailField || dateField ? `${inputId || inputKey}-hint` : undefined;
        const hasOtherOption = options.includes('Other');
        const isOtherSelected =
            hasOtherOption
            && value !== ''
            && (value === 'Other' || !options.includes(value));

        if (disabled && emailField) {
            return <output id={inputId} aria-label={label} className={`block ${compact ? 'min-h-7' : 'min-h-8'} w-full select-text break-all rounded border ${fieldSize}`}>
                {value}
            </output>;
        }

        if (dateField) {
            if (disabled) {
                return <output id={inputId} aria-label={label} className={`block ${compact ? 'min-h-7' : 'min-h-8'} w-full rounded border ${fieldSize}`}>
                    {value || 'Select a date'}
                </output>;
            }
            return (
                <>
                    <input
                        className={fieldClass}
                        type="date"
                        id={inputId}
                        aria-label={label}
                        aria-invalid={invalid || undefined}
                        aria-describedby={[errorId, hintId].filter(Boolean).join(' ') || undefined}
                        value={mmddyyyyToIsoDate(value)}
                        onChange={(event) => onChange(isoDateToMmddyyyy(event.target.value))}
                    />
                    <p id={hintId} className={`${compact ? 'mt-0.5 text-[0.6875rem]' : 'mt-1 text-xs'} text-muted-foreground`}>
                        {compact ? 'Reminder starts 7 days before due date.' : 'A daily reminder is sent when the date is within 7 days.'}
                    </p>
                </>
            );
        }

        if (disabled && (question.question_id === 'operation' || question.field_type === 'multiselect' || question.field_type === 'select')) {
            return <output id={inputId} aria-label={label} className={`block ${compact ? 'min-h-7' : 'min-h-8'} w-full rounded border ${fieldSize}`}>
                {value ? value.split('|').join(', ') : 'Select...'}
            </output>;
        }

        if (question.question_id === 'operation' || question.field_type === 'multiselect') {
            return <OperationInput key={inputKey} options={options} value={value} onChange={onChange}
            label={label} errorId={errorId} invalid={invalid} disabled={disabled}
            multiselect operation={question.question_id === 'operation'} inputId={inputId || inputKey} />;
        }

        if (question.field_type === 'select') {
            return (
                <>
                    <select
                        className={fieldClass}
                        id={inputId}
                        disabled={disabled}
                        aria-label={label}
                        aria-invalid={invalid || undefined}
                        aria-describedby={errorId}
                        value={isOtherSelected ? 'Other' : value}
                        onChange={(event) => onChange(event.target.value)}
                    >
                        <option value="">Select...</option>
                        {value && !options.includes(value) && !isOtherSelected ? (
                            <option value={value}>{value} (current value)</option>
                        ) : null}
                        {options.map((option) => (
                            <option key={option} value={option}>
                                {option}
                            </option>
                        ))}
                    </select>

                    {isOtherSelected ? (
                        <input
                            className={`mt-1 ${fieldClass}`}
                            type="text"
                            readOnly={disabled}
                            aria-label={`Specify other value for ${label}`}
                            aria-invalid={invalid || undefined}
                            aria-describedby={errorId}
                            placeholder="Please specify"
                            value={value === 'Other' ? '' : value}
                            onChange={(event) => onChange(event.target.value)}
                        />
                    ) : null}
                </>
            );
        }

        if (question.field_type === 'textarea') {
            return (
                <textarea
                    className={`${compact ? 'min-h-7' : 'min-h-20'} ${fieldClass}`}
                    id={inputId}
                    rows={compact ? 1 : undefined}
                    readOnly={disabled}
                    aria-label={label}
                    aria-invalid={invalid || undefined}
                    aria-describedby={errorId}
                    placeholder={question.question_id === 'nsb_comment' ? 'Explain why this is Non-Synergy-Build' : undefined}
                    value={value}
                    onChange={(event) => onChange(event.target.value)}
                />
            );
        }

        return (
            <>
                <input
                    className={fieldClass}
                    type="text"
                    inputMode={emailField ? 'email' : undefined}
                    id={inputId}
                    readOnly={disabled}
                    autoComplete={emailField ? 'off' : undefined}
                    spellCheck={emailField ? false : undefined}
                    aria-label={label}
                    aria-invalid={invalid || undefined}
                    aria-describedby={[errorId, hintId].filter(Boolean).join(' ') || undefined}
                    placeholder={emailField ? 'name@intel.com, team-dl@intel.com'
                        : question.question_id === 'tp_name' ? 'Letters, digits, % only'
                        : question.question_id === 'nsb_comment' ? 'Explain why this is Non-Synergy-Build' : undefined}
                    value={value}
                    onChange={(event) => onChange(event.target.value)}
                />
                {emailField ? <p id={hintId} className={`${compact ? 'mt-0.5 text-[0.6875rem]' : 'mt-1 text-xs'} text-muted-foreground`}>
                    {compact ? 'Comma or semicolon separated.' : 'Separate multiple emails with a comma or semicolon.'}
                </p> : null}
            </>
        );
    }

    function renderCell(question, module) {
        const moduleKey = module.module_key;
        const selected = selectedModules.includes(moduleKey);
        const applicable = isQuestionApplicableToModule(question, moduleKey);
        const editable = selected && applicable && (role === 'ALL' || question.role === role)
            && canEditCell(question, moduleKey);
        const cellKey = getCellKey(question.question_id, moduleKey);
        const value = cells[cellKey] || '';
        const error = errors[cellKey];
        const errorId = error ? `${instanceId}-${cellKey}-error` : undefined;
        const missing = isRequired(question, moduleKey) && !String(value).trim();
        const label = `${question.display_label || question.header || question.question_id} - ${module.module_label || moduleKey}`;

        if (!selected || !applicable) {
            return (
                <td
                    key={moduleKey}
                    className="min-w-32 border-b border-r border-table-border bg-muted p-2 text-center text-xs text-muted-foreground"
                >
                    {!selected ? <span className="sr-only">Not applicable</span> : 'N/A'}
                </td>
            );
        }

        if (!editable) {
            return (
                <td
                    key={moduleKey}
                    className="min-w-32 border-b border-r border-table-border bg-muted p-2 text-xs text-muted-foreground"
                >
                    <output aria-label={label} className="block select-text break-all">{value || 'Read only'}</output>
                </td>
            );
        }

        const cellQuestion = question.options_by_module?.[moduleKey]
            ? { ...question, options: question.options_by_module[moduleKey] }
            : question;

        return (
            <td key={moduleKey}
                ref={(node) => { if (node) fieldRefs.current.set(cellKey, node); else fieldRefs.current.delete(cellKey); }}
                className={`min-w-40 border-b border-r border-table-border p-2 ${missing ? 'border-l-2 border-l-status-warning-foreground/70 bg-status-warning/50' : 'bg-background'} ${pulseKey === cellKey ? 'ring-2 ring-status-warning-foreground motion-safe:animate-pulse' : ''}`}>
                {missing ? <span className="sr-only">Required</span> : null}
                {renderFieldInput(
                    cellQuestion,
                    value,
                    (nextValue) => handleCellChange(question.question_id, moduleKey, nextValue),
                    label,
                    errorId,
                    `${submissionId || 'new'}-${cellKey}`,
                    locked,
                )}

                {error ? (
                    <div id={errorId} className="mt-1 text-xs text-destructive">{error}</div>
                ) : null}
            </td>
        );
    }

    function renderSharedField(question) {
        const applicableModules = selectedModules.filter((moduleKey) =>
            isQuestionApplicableToModule(question, moduleKey),
        );
        const value = getFirstAnswerForQuestion(question, selectedModules, cells);
        const cellKey = getCellKey(question.question_id, applicableModules[0] || 'shared');
        const error = applicableModules.map((moduleKey) => errors[getCellKey(question.question_id, moduleKey)]).find(Boolean);
        const errorId = error ? `${instanceId}-${cellKey}-error` : undefined;
        const label = question.display_label || question.header || question.question_id;
        const inputId = `${instanceId}-${question.question_id}`;
        const missing = applicableModules.some((key) => isRequired(question, key))
            && !String(value).trim();

        return (
            <div key={question.question_id}
                ref={(node) => { applicableModules.forEach((key) => {
                    const fieldKey = getCellKey(question.question_id, key);
                    if (node) fieldRefs.current.set(fieldKey, node);
                    else fieldRefs.current.delete(fieldKey);
                }); }}
                className={`min-w-0 space-y-0.5 ${missing ? 'border-l-2 border-l-status-warning-foreground/70 bg-status-warning/50 pl-2' : ''} ${pulseKey?.startsWith(`${question.question_id}__`) ? 'ring-2 ring-status-warning-foreground motion-safe:animate-pulse' : ''}`}>
                {missing ? <span className="sr-only">Required</span> : null}
                <div className="flex items-center gap-1">
                    <label htmlFor={inputId} className="min-w-0 break-words text-[0.6875rem] leading-tight font-medium">
                        {label}{(question.required || question.question_id === 'nsb_comment') ? <span className="ml-1 text-destructive">*</span> : null}
                    </label>
                    {renderDescription(question)}
                </div>
                {renderFieldInput(
                    question, value,
                    (nextValue) => handleSharedFieldChange(question, nextValue),
                    label, errorId, undefined, !applicableModules.length || !applicableModules.every((key) => canEditCell(question, key)) || (role !== 'ALL' && question.role !== role), inputId, true,
                )}
                {error ? (
                    <div id={errorId} className="mt-0.5 text-xs text-destructive">{error}</div>
                ) : null}
            </div>
        );
    }

    function renderDescription(question, inverse = false) {
        const label = question.display_label || question.header || question.question_id;
        const hasDescription = Boolean(question.description?.trim());

        return (
            <Popover onOpenChange={(open) => {
                if (!open && editingDescriptionId === question.question_id) {
                    setEditingDescriptionId(null);
                }
            }}>
                <PopoverTrigger asChild>
                    <button
                        type="button"
                        aria-label={`${hasDescription ? 'Description' : 'Add description'} for ${label}`}
                        title={`${hasDescription ? 'Description' : 'Add description'} for ${label}`}
                        className={`shrink-0 rounded-sm p-0.5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring ${inverse ? 'text-white' : 'text-muted-foreground'}`}
                    >
                        <Info
                            aria-hidden="true"
                            className={`size-4 ${hasDescription ? inverse ? 'fill-white text-primary' : 'fill-foreground text-background' : ''}`}
                        />
                    </button>
                </PopoverTrigger>
                <PopoverContent className="w-72 max-w-[calc(100vw-2rem)] space-y-2 text-sm" align="start">
                    {editingDescriptionId === question.question_id ? (
                        <>
                            <label htmlFor={`${instanceId}-${question.question_id}-description`} className="font-medium">
                                Description for {label}
                            </label>
                            <textarea
                                id={`${instanceId}-${question.question_id}-description`}
                                className="min-h-20 w-full rounded border px-2 py-1 text-sm"
                                value={descriptionDrafts[question.question_id] ?? ''}
                                onChange={(event) => setDescriptionDrafts((previous) => ({
                                    ...previous,
                                    [question.question_id]: event.target.value,
                                }))}
                            />
                            <div className="flex gap-2">
                                <Button type="button" size="sm" onClick={() => handleSaveDescription(question.question_id)} disabled={loading || locked}>Save</Button>
                                <Button type="button" size="sm" variant="outline" onClick={() => setEditingDescriptionId(null)}>Cancel</Button>
                            </div>
                        </>
                    ) : (
                        <>
                            <p className="whitespace-pre-wrap break-words">{question.description || 'No description yet'}</p>
                            <Button type="button" size="sm" variant="outline" disabled={locked} onClick={() => startEditingDescription(question)}>
                                {hasDescription ? 'Edit description' : 'Add description'}
                            </Button>
                        </>
                    )}
                </PopoverContent>
            </Popover>
        );
    }

    return (
        <div className="flex min-w-0 flex-col gap-3 md:min-h-0 md:flex-1 md:overflow-hidden">
            <div className="flex shrink-0 flex-wrap items-center gap-2">
                <h1 className="sr-only">Product Info</h1>
                {modeSwitch}
                <label className="ml-1 text-sm font-medium" htmlFor="matrix-role">Role</label>
                <select
                    id="matrix-role"
                    className="h-9 rounded-md border bg-background px-2 text-sm"
                    value={role}
                    onChange={(event) => handleRoleChange(event.target.value)}
                    disabled={loading || locked || isME}
                >
                    <option value="TI">TI</option>
                    <option value="ME">ME</option>
                    <option value="ALL">View All (TI + ME)</option>
                </select>
                <Popover open={modulesOpen} onOpenChange={setModulesOpen}>
                    <PopoverTrigger asChild>
                        <Button type="button" variant="outline" size="sm" aria-label={`Show columns (${visibleModules.length})`} disabled={!modules.length}>
                            Show columns ({visibleModules.length}) <ChevronsUpDown aria-hidden="true" className="ml-2 size-4" />
                        </Button>
                    </PopoverTrigger>
                    <PopoverContent className="w-64 p-0" align="start">
                        <Command>
                            <CommandInput placeholder="Search modules" aria-label="Search modules" />
                            <CommandList>
                                <CommandEmpty>No modules found.</CommandEmpty>
                                <CommandGroup>
                                    {sortedModules.map((module) => (
                                        <CommandItem
                                            key={module.module_key}
                                            value={`${module.module_label || module.module_key} ${module.module_key}`}
                                            disabled={!module.enabled_default}
                                            onSelect={() => setVisibleModules((previous) => previous.includes(module.module_key)
                                                ? previous.filter((key) => key !== module.module_key)
                                                : [...previous, module.module_key])}
                                        >
                                            <Checkbox checked={visibleModules.includes(module.module_key)} tabIndex={-1} className="pointer-events-none mr-2" />
                                            {module.module_label || module.module_key}
                                        </CommandItem>
                                    ))}
                                </CommandGroup>
                            </CommandList>
                        </Command>
                    </PopoverContent>
                </Popover>
                <Button type="button" size="sm" variant="outline"
                    className={missingKeys.length ? 'border-status-warning-foreground text-status-warning-foreground' : ''}
                    onClick={nextMissing} disabled={!missingKeys.length || locked}>
                    {missingKeys.length ? `Next missing (${missingKeys.length})` : 'All required filled'}
                </Button>
                <div className="ml-auto flex items-center gap-2">
                    {!isAuthenticated && <Link className="text-sm underline" to={loginPath(location.pathname + location.search)}>Log in to edit</Link>}
                    {(isME || permissions.can_create_product) && <Button type="button" size="sm" variant="outline" onClick={handleSaveDraft} disabled={loading || locked || Boolean(conflict) || !selectedModules.length}>
                        {loading ? 'Working...' : isME ? 'Save' : 'Save draft'}
                    </Button>}
                    {!isME && (submissionId ? submissionPermissions?.can_edit : permissions.can_create_product) && (
                        <Button type="button" size="sm" variant="outline" onClick={handleDuplicateTicket}
                            disabled={loading || locked || Boolean(conflict) || !submissionId || submissionStatus !== 'draft'}
                            title={!submissionId
                                ? 'Save draft first, only saved draft tickets can be duplicated'
                                : submissionStatus !== 'draft'
                                    ? 'Only saved draft tickets can be duplicated'
                                    : 'Create a new draft ticket from the current data'}>
                            {loading ? 'Working...' : 'Duplicate ticket'}
                        </Button>
                    )}
                    {!isME && (submissionId ? submissionPermissions?.can_submit_ti : permissions.can_create_product) && !submissionStatus?.includes('final') && submissionStatus !== 'waiting_me' &&
                        <Button type="button" size="sm" variant="outline" onClick={handleSubmitTI} disabled={loading || locked || Boolean(conflict) || !selectedModules.length}>Submit TI part</Button>}
                    {!isME && (submissionId ? submissionPermissions?.can_final : permissions.can_create_product) &&
                        <Button type="button" size="sm" onClick={handleSubmitFinal} disabled={loading || locked || Boolean(conflict) || !selectedModules.length}>
                            {loading ? 'Working...' : 'Final submit'}
                        </Button>}
                </div>
            </div>

            {submissionStatus === 'final' ? (
                <div className="flex shrink-0 items-center justify-between gap-2 rounded border border-table-border bg-muted px-3 py-2 text-sm">
                    <span>{locked ? 'Only TI or admins can edit final submissions' : 'Editing final submission — saving creates a linked revision'}</span>
                    {!locked && <label className="flex items-center gap-2">Reason for edit (optional)
                        <input className="rounded border bg-background px-2 py-1" value={editReason}
                            onChange={(event) => setEditReason(event.target.value)} />
                    </label>}
                </div>
            ) : null}

            {conflict && (
                <div role="alert" className="shrink-0 rounded border border-destructive/30 p-3 text-sm text-destructive">
                    <p>{conflict.message}</p>
                    <Button type="button" size="sm" variant="outline" className="mt-2" onClick={reloadLatest} disabled={loading}>
                        {loading ? 'Reloading...' : 'Reload latest'}
                    </Button>
                </div>
            )}
            {(statusMessage || loading || moduleLoadError) ? (
                <div className="shrink-0 text-sm" role={statusKind === 'error' ? 'alert' : 'status'} aria-live="polite">
                    {statusKind === 'error' && typeof statusMessage !== 'string' ? (
                        <details open className="rounded border border-destructive/30 px-2 py-1 text-destructive">
                            <summary className="cursor-pointer">Submit failed. Show details</summary>
                            <div className="mt-1">{statusMessage}</div>
                        </details>
                    ) : (
                        <span className={statusKind === 'error' ? 'text-destructive' : ''}>
                            {loading ? 'Working... ' : ''}{statusMessage}
                        </span>
                    )}
                    {moduleLoadError ? <Button type="button" size="sm" variant="outline" className="ml-2" onClick={loadModules} disabled={loading}>Retry</Button> : null}
                </div>
            ) : null}

            {submissionId ? (
                <div className="flex shrink-0 flex-wrap items-center justify-between gap-2 rounded-md border bg-muted px-3 py-1 text-sm">
                    <div className="flex items-center gap-2">
                        <span>Editing submission ID: {submissionId}</span>
                        {previousId ? (
                            <span
                                className="rounded-full border px-2 py-0.5 text-xs font-medium"
                                title={`Revision of ${previousId}`}
                            >
                                Rev of {previousId.slice(0, 8)}
                            </span>
                        ) : null}
                        <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${submissionStatus === 'draft'
                            ? 'bg-status-warning text-status-warning-foreground'
                            : submissionStatus === 'waiting_me' ? 'bg-status-info text-status-info-foreground'
                                : 'bg-status-success text-status-success-foreground'}`}>
                            {submissionStatus === 'draft' ? 'Draft' : submissionStatus === 'waiting_me' ? 'Waiting for ME' : 'Final'}
                        </span>
                    </div>
                    {permissions.can_create_product && <button type="button" className="rounded-md border px-3 py-1 text-sm focus-visible:ring-2 focus-visible:ring-ring" onClick={resetForm}>
                        New Submission
                    </button>}
                </div>
            ) : null}

            {submissionId && submissionStatus === 'waiting_me' && meReview ? (
                <section aria-label="ME review" className={`flex shrink-0 flex-wrap items-center gap-2 rounded-md border px-3 py-1.5 text-sm ${meReview.complete
                    ? 'border-status-success-foreground/40 bg-status-success text-status-success-foreground' : 'bg-card'}`}>
                    <span className="font-medium">
                        {meReview.total
                            ? `ME review ${meReview.reviewed_count}/${meReview.total}`
                            : 'No PdO owner set: TI completes the ME fields'}
                    </span>
                    {meReview.modules.filter((module) => module.owners?.length).map((module) => (
                        <span key={module.module_key}
                            className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-xs ${module.reviewed
                                ? 'border-status-success-foreground/40 bg-status-success text-status-success-foreground'
                                : 'text-muted-foreground'}`}
                            title={`Owner: ${module.owners.join(', ')}`}>
                            {module.reviewed && <Check className="size-3" aria-hidden="true" />}
                            {module.module_key}
                            <span className="sr-only">{module.reviewed ? ' reviewed' : ' pending'}</span>
                        </span>
                    ))}
                    {meReview.complete && !isME && <span>All MEs reviewed. Ready for final submit.</span>}
                    {submissionPermissions?.can_me_review && myReviewModules.length > 0 && (
                        <Button type="button" size="sm" className="ml-auto h-7"
                            variant={myReviewDone ? 'outline' : 'default'}
                            disabled={meReviewSaving || loading || isDirty || Boolean(conflict)}
                            title={isDirty ? 'Save your changes first' : undefined}
                            onClick={() => handleMeReview(!myReviewDone)}>
                            {meReviewSaving ? 'Working...'
                                : myReviewDone ? (isME ? 'Reopen my review' : 'Reopen ME review')
                                    : (isME ? 'Mark my review done' : 'Mark ME review done')}
                        </Button>
                    )}
                </section>
            ) : null}

            {sharedQuestions.length || modules.length ? (
                <div className="grid shrink-0 grid-cols-2 gap-x-3 gap-y-1.5 md:grid-cols-3 lg:grid-cols-4 xl:grid-cols-5">
                    <div className="min-w-0 space-y-0.5">
                        <span id={`${instanceId}-applicable-label`} className="block text-[0.6875rem] leading-tight font-medium">Applicable modules</span>
                        <Popover open={applicableOpen} onOpenChange={setApplicableOpen}>
                            <PopoverTrigger asChild>
                                <Button type="button" variant="outline" className="h-7 w-full min-w-0 justify-between px-1.5 py-0 text-xs font-normal [&_svg]:size-3.5"
                                    aria-labelledby={`${instanceId}-applicable-label`}
                                    disabled={locked || loading || !modules.length}>
                                    <span className="truncate">{selectedModules.length
                                        ? `${selectedModules.length} applicable: ${selectedModules.join(', ')}`
                                        : 'Select applicable modules'}</span>
                                    <ChevronsUpDown className="ml-2 shrink-0" aria-hidden="true" />
                                </Button>
                            </PopoverTrigger>
                            <PopoverContent align="start" className="w-64 p-0">
                                <Command>
                                    <CommandInput placeholder="Search applicable modules" />
                                    <CommandList>
                                        <CommandEmpty>No modules found.</CommandEmpty>
                                        <CommandGroup>
                                            {sortedModules.map((module) => (
                                                <CommandItem key={module.module_key}
                                                    value={`${module.module_label || module.module_key} ${module.module_key}`}
                                                    disabled={!module.enabled_default || loading}
                                                    onSelect={() => handleModuleToggle(module.module_key)}>
                                                    <Checkbox checked={selectedModules.includes(module.module_key)} tabIndex={-1} className="pointer-events-none mr-2" />
                                                    {module.module_label || module.module_key}
                                                </CommandItem>
                                            ))}
                                        </CommandGroup>
                                    </CommandList>
                                </Command>
                            </PopoverContent>
                        </Popover>
                        {selectedModules.length ? <div className="flex flex-wrap gap-1">{selectedModules.map((key) =>
                            <span key={key} className="rounded border px-1 text-xs">{key}</span>)}</div> : null}
                    </div>
                    {sharedQuestions.map(renderSharedField)}
                </div>
            ) : null}

            {hiddenApplicable.length ? (
                <div className="flex shrink-0 items-center gap-2 text-xs" role="status">
                    {hiddenApplicable.length} applicable modules hidden · {missingKeys.length} required cells missing
                    <Button type="button" variant="outline" size="sm" onClick={() => setVisibleModules((previous) => [...new Set([...previous, ...selectedModules])])}>
                        Show all applicable
                    </Button>
                </div>
            ) : null}

            <div ref={tableRef} className={`min-h-[320px] min-w-0 overflow-auto rounded-md border border-table-border bg-card md:min-h-0 md:flex-1 ${scrollbarClassName}`}>
                {selectedModules.length === 0 ? (
                    <div className="flex h-full min-h-[320px] flex-col items-center justify-center gap-3 p-4 text-center text-sm text-muted-foreground">
                        <p>Select applicable modules to start</p>
                        <Button type="button" variant="outline" onClick={() => setApplicableOpen(true)} disabled={!modules.length || locked}>Select applicable modules</Button>
                    </div>
                ) : (
                <table style={{ minWidth: 48 + 256 + 64 + selectedModuleDetails.length * 160 }}
                    className="w-full table-fixed border-separate border-spacing-0 text-sm">
                    <thead>
                        <tr className="bg-table-header text-table-header-foreground">
                            <th style={numberColumn} className="sticky top-0 z-30 border-b border-r border-white/20 bg-table-header p-2">
                                No
                            </th>
                            <th style={labelColumn} className="sticky top-0 z-30 border-b-2 border-r-2 border-white/20 bg-table-header py-2 pl-2 pr-3 text-left shadow-[2px_0_4px_-2px_rgba(0,0,0,0.15)]">
                                Header
                            </th>
                            <th className="sticky top-0 z-20 w-16 border-b border-r border-white/20 bg-table-header p-2">
                                Role
                            </th>

                            {selectedModuleDetails.map((module) => (
                                <th
                                    key={module.module_key}
                                    scope="col"
                                    tabIndex={-1}
                                    data-module-key={module.module_key}
                                    className="sticky top-0 z-20 w-40 border-b border-r border-white/20 bg-table-header p-2"
                                >
                                    {module.module_label || module.module_key}
                                    {!isME && role === 'TI' && selectedModules.includes(module.module_key) &&
                                        <span className="mt-1 block rounded bg-status-info px-1 text-xs text-status-info-foreground">ME: {meMissingByModule[module.module_key]} required missing</span>}
                                    {selectedModules.includes(module.module_key) ? (() => {
                                        const required = questions.filter((question) => isRequired(question, module.module_key));
                                        const filled = required.filter((question) => String(expanded[getCellKey(question.question_id, module.module_key)] || '').trim()).length;
                                        return <span className="mt-1 flex items-center justify-center gap-1 text-xs"
                                            aria-label={`${module.module_key}: ${filled} of ${required.length} required filled`}>
                                            {filled}/{required.length} {filled === required.length ? <Check className="size-3" aria-hidden="true" /> : null}
                                        </span>;
                                    })() : null}
                                </th>
                            ))}
                        </tr>
                    </thead>

                    <tbody>
                        {tableQuestions.length === 0 ? (
                            <tr>
                                <td
                                    className="border-b border-r border-table-border p-3 text-muted-foreground"
                                    colSpan={3 + selectedModuleDetails.length}
                                >
                                    No matrix rows found.
                                </td>
                            </tr>
                        ) : null}

                        {tableQuestions.map((question, index) => (
                            <tr key={question.question_id} className="group even:bg-table-stripe hover:bg-table-hover">
                                <td style={numberColumn} className="sticky z-10 border-b border-r border-table-border bg-table-frozen p-2 text-center group-hover:bg-table-hover">
                                    {index + 1}
                                </td>

                                <th scope="row" style={labelColumn} className="sticky z-10 border-b-2 border-r-2 border-table-border bg-table-frozen py-2 pl-2 pr-3 text-left align-top font-medium text-foreground shadow-[2px_0_4px_-2px_rgba(0,0,0,0.15)] [overflow-wrap:anywhere]">
                                    <span className="flex items-start gap-1">
                                        <span className="min-w-0 flex-1">
                                            {question.display_label || question.header || question.question_id}
                                            {question.required ? <span className="ml-1 text-status-warning-foreground">*</span> : null}
                                        </span>
                                        {renderDescription(question)}
                                    </span>
                                    {APPLY_TO_ALL_QUESTION_IDS.has(question.question_id) && (() => {
                                        const { source, targets } = applyTargets(question);
                                        return <Button type="button" size="sm" variant="outline"
                                            className="mt-1 h-7 border-primary/40 bg-card px-1.5 text-xs text-foreground hover:bg-accent hover:text-foreground focus-visible:ring-2 focus-visible:ring-ring"
                                            aria-label={`Apply ${question.display_label || question.header || question.question_id} to all selected modules`}
                                            disabled={!source || !targets.length || loading || locked}
                                            onClick={() => handleApply(question)}>
                                            <CopyCheck aria-hidden="true" className="mr-1 size-3.5" /> Apply to all
                                        </Button>;
                                    })()}
                                </th>

                                <td className="border-b border-r border-table-border p-2 text-center font-medium">
                                    {question.role}
                                </td>

                                {selectedModuleDetails.map((module) => renderCell(question, module))}
                            </tr>
                        ))}
                    </tbody>
                </table>
                )}
            </div>
            {mailReview && (
                <Dialog open onOpenChange={(open) => { if (!open && !mailReview.saving) setMailReview(null); }}>
                    <DialogContent className="flex max-h-[90dvh] w-[calc(100vw-2rem)] max-w-3xl flex-col overflow-hidden">
                        <DialogHeader>
                            <DialogTitle>Review the notification mail</DialogTitle>
                            <DialogDescription>
                                This mail is sent when you submit final. Review the recipients and the
                                message, then confirm. Closing this dialog cancels the submit and saves nothing.
                            </DialogDescription>
                        </DialogHeader>
                        {submissionStatus === 'waiting_me' && meReview?.pending?.length > 0 && (
                            <p role="status" className="rounded border border-status-warning-foreground/40 bg-status-warning px-3 py-2 text-sm text-status-warning-foreground">
                                ME review is still pending for {meReview.pending.join(', ')}. You can still submit final.
                            </p>
                        )}
                        {mailReview.loading ? (
                            <p className="py-6 text-sm text-muted-foreground">Preparing the mail...</p>
                        ) : (
                            <div className={`min-h-0 space-y-3 overflow-y-auto pr-1 ${scrollbarClassName}`}>
                                <div>
                                    <label htmlFor="mail-review-to" className="text-sm font-medium">To</label>
                                    <input
                                        id="mail-review-to"
                                        type="text"
                                        spellCheck={false}
                                        autoComplete="off"
                                        className="mt-1 w-full rounded border border-input bg-card px-2 py-1 text-sm"
                                        value={mailReview.toDraft}
                                        onChange={(event) => setMailReview((current) => ({ ...current, toDraft: event.target.value, error: '' }))}
                                    />
                                    <p className="mt-1 text-xs text-muted-foreground">Separate multiple addresses with a comma or semicolon.</p>
                                </div>
                                <div>
                                    <label htmlFor="mail-review-cc" className="text-sm font-medium">Cc</label>
                                    <input
                                        id="mail-review-cc"
                                        type="text"
                                        spellCheck={false}
                                        autoComplete="off"
                                        className="mt-1 w-full rounded border border-input bg-card px-2 py-1 text-sm"
                                        value={mailReview.ccDraft}
                                        onChange={(event) => setMailReview((current) => ({ ...current, ccDraft: event.target.value, error: '' }))}
                                    />
                                    <p className="mt-1 text-xs text-muted-foreground">
                                        The ICMPCS working group (vnat.ted.icm.pcs.wg@intel.com) is always copied.
                                    </p>
                                </div>
                                <div>
                                    <span className="text-sm font-medium">Bcc (fixed)</span>
                                    <p className="mt-1 select-text break-all text-sm text-muted-foreground">
                                        {mailReview.bcc.length ? mailReview.bcc.join(', ') : 'None'}
                                    </p>
                                    <p className="text-xs text-muted-foreground">Admins are copied automatically and cannot be changed.</p>
                                </div>
                                <div>
                                    <span className="text-sm font-medium">Subject</span>
                                    <p className="mt-1 break-words text-sm">{mailReview.subject || '-'}</p>
                                </div>
                                <div>
                                    <span className="text-sm font-medium">Message</span>
                                    <div
                                        className="mt-1 max-h-64 overflow-y-auto rounded border border-table-border p-3 text-sm [overflow-wrap:anywhere]"
                                        dangerouslySetInnerHTML={{ __html: mailReview.bodyHtml || mailReview.bodyText }}
                                    />
                                </div>
                                {mailReview.error && <p role="alert" className="text-sm text-destructive">{mailReview.error}</p>}
                            </div>
                        )}
                        <DialogFooter className="gap-2">
                            <Button type="button" variant="outline" disabled={mailReview.saving} onClick={() => setMailReview(null)}>
                                Cancel
                            </Button>
                            <Button type="button" disabled={mailReview.loading || mailReview.saving} onClick={confirmMailReview}>
                                {mailReview.saving ? 'Submitting...' : 'Confirm and submit final'}
                            </Button>
                        </DialogFooter>
                    </DialogContent>
                </Dialog>
            )}
            <AlertDialog open={Boolean(pendingApply)} onOpenChange={(open) => !open && setPendingApply(null)}>
                <AlertDialogContent>
                    <AlertDialogHeader>
                        <AlertDialogTitle>Overwrite {pendingApply?.overwriteCount} cells?</AlertDialogTitle>
                        <AlertDialogDescription>Existing answers in these modules will be replaced.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                        <AlertDialogCancel>Cancel</AlertDialogCancel>
                        <AlertDialogAction onClick={() => commitApply(pendingApply.question, pendingApply.source, pendingApply.targets)}>Overwrite</AlertDialogAction>
                    </AlertDialogFooter>
                </AlertDialogContent>
            </AlertDialog>
            <AlertDialog open={Boolean(pendingRemove)} onOpenChange={(open) => !open && setPendingRemove(null)}>
                <AlertDialogContent>
                    <AlertDialogHeader>
                        <AlertDialogTitle>Remove {pendingRemove?.moduleKey}?</AlertDialogTitle>
                        <AlertDialogDescription>Its {pendingRemove?.count} filled cells will be deleted.</AlertDialogDescription>
                    </AlertDialogHeader>
                    <AlertDialogFooter>
                        <AlertDialogCancel>Cancel</AlertDialogCancel>
                        <AlertDialogAction onClick={() => changeApplicable(pendingRemove.moduleKey, true)}>Remove</AlertDialogAction>
                    </AlertDialogFooter>
                </AlertDialogContent>
            </AlertDialog>
        </div>
    );
}
