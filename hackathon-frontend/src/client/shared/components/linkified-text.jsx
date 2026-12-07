/* eslint-disable react-refresh/only-export-components -- helpers intentionally live beside the component */
import { ExternalLink } from 'lucide-react';

const URL_PATTERN = /https?:\/\/[^\s<>"']+/gi;
const TRAILING_PUNCTUATION = /[.,;:!?]+$/;
const count = (text, char) => text.split(char).length - 1;

/** Returns the trailing punctuation to move out of the URL; closing brackets only when unbalanced. */
function trailingOf(raw) {
    let end = raw.length;
    while (end > 0) {
        const rest = raw.slice(0, end);
        const last = rest[end - 1];
        if (TRAILING_PUNCTUATION.test(last)) end -= 1;
        else if (last === ')' && count(rest, ')') > count(rest, '(')) end -= 1;
        else if (last === ']' && count(rest, ']') > count(rest, '[')) end -= 1;
        else break;
    }
    return raw.slice(end);
}

function hostOf(url) {
    try {
        return new URL(url).hostname;
    } catch {
        return '';
    }
}

/**
 * Splits text into plain and URL parts. Trailing punctuation stays with the plain text.
 * @returns {{ type: 'text' | 'url', value: string }[]}
 */
function splitText(text) {
    const parts = [];
    let lastIndex = 0;
    const push = (type, value) => {
        if (!value) return;
        const last = parts[parts.length - 1];
        if (type === 'text' && last && last.type === 'text') {
            last.value += value;
        } else {
            parts.push({ type, value });
        }
    };

    for (const match of text.matchAll(URL_PATTERN)) {
        const raw = match[0];
        const trailing = trailingOf(raw);
        const url = trailing ? raw.slice(0, raw.length - trailing.length) : raw;
        push('text', text.slice(lastIndex, match.index));
        if (/^https?:\/\/$/i.test(url)) {
            push('text', raw);
        } else {
            push('url', url);
            push('text', trailing);
        }
        lastIndex = match.index + raw.length;
    }
    push('text', text.slice(lastIndex));
    return parts;
}

export function hasUrl(text) {
    if (!text) return false;
    return splitText(String(text)).some((part) => part.type === 'url');
}

export function stripUrls(text) {
    if (!text) return '';
    return splitText(String(text))
        .map((part) => (part.type === 'url' ? 'link' : part.value))
        .join('');
}

export default function LinkifiedText({ text, className }) {
    if (text === null || text === undefined || text === '') return null;
    const parts = splitText(String(text));
    const urlParts = parts.filter((part) => part.type === 'url');
    const urlCount = urlParts.length;

    return (
        <span className={className}>
            {parts.map((part, index) => {
                if (part.type === 'text') return part.value;
                const urlIndex = urlParts.indexOf(part) + 1;
                const label = urlCount > 1 ? `Link ${urlIndex}` : 'Link';
                const host = hostOf(part.value);
                const ariaLabel = `Open ${urlCount > 1 ? `link ${urlIndex}` : 'link'}${host ? ` to ${host}` : ''} (new tab)`;
                return (
                    <a
                        key={`${index}-${urlIndex}`}
                        href={part.value}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-0.5 text-table-link underline underline-offset-2 focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
                        aria-label={ariaLabel}
                    >
                        {label}
                        <ExternalLink className="size-3" aria-hidden="true" />
                    </a>
                );
            })}
        </span>
    );
}
