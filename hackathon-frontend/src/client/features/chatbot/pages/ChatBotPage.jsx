import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { Avatar, ConfigProvider, theme as antdTheme } from 'antd';
import { Bubble, Prompts, Sender } from '@ant-design/x';
import {
    CircleAlert,
    CircleCheck,
    DownloadIcon,
    RotateCcw,
    SearchIcon,
    UserIcon,
} from 'lucide-react';
import {
    useGetChatHealthQuery,
    useSendChatMessageMutation,
} from '@/app/api/chatApi';
import { useTheme } from '@/shared/components/theme-provider/theme-provider';
import { useAuth } from '@/shared/hooks/useAuth';

// Dark navy + gold palette taken from the login screen.
const darkChatTheme = {
    algorithm: antdTheme.darkAlgorithm,
    token: {
        colorPrimary: '#ffeba7',
        colorTextLightSolid: '#102770',
        colorBgBase: '#14161f',
        colorBgLayout: '#14161f',
        colorBgContainer: '#1f2029',
        colorBgElevated: '#262733',
        colorBorder: 'rgba(255, 255, 255, 0.12)',
        colorBorderSecondary: 'rgba(255, 255, 255, 0.08)',
        colorText: '#f4f3f5',
        colorTextSecondary: '#c4c3ca',
        colorTextTertiary: '#9b9aab',
        borderRadius: 10,
        fontFamily: 'inherit',
    },
};

// Intel Light tokens: let the chat surface follow the app's light theme.
const lightChatTheme = {
    algorithm: antdTheme.defaultAlgorithm,
    token: {
        colorPrimary: '#0068B5',
        colorTextLightSolid: '#FFFFFF',
        colorBgBase: '#F5F7FA',
        colorBgLayout: '#F5F7FA',
        colorBgContainer: '#FFFFFF',
        colorBgElevated: '#FFFFFF',
        colorBorder: '#ADB9C7',
        colorBorderSecondary: '#D5E0EB',
        colorText: '#17253F',
        colorTextSecondary: '#44526A',
        colorTextTertiary: '#5F6F86',
        borderRadius: 10,
        fontFamily: 'inherit',
    },
};

const QUICK_PROMPTS_BY_ROLE = {
    me: [
        'What is in my review queue?',
        'Which submissions are waiting for ME review?',
        'What is the View 3 completion?',
        'List the HDMx action items',
    ],
    ti: [
        'Which submissions are due soon?',
        'Which submissions are waiting for ME review?',
        'What is the View 3 completion?',
        'How many submissions are draft?',
    ],
    admin: [
        'Which submissions are due soon?',
        'What is the View 3 completion?',
        'Which submissions are waiting for ME review?',
        'Summarize the View 2 action items.',
    ],
    viewer: [
        'What is the View 3 completion?',
        'Summarize the View 2 action items.',
        'What solutions exist in the GL-MQR catalogue?',
        'Which modules have the most XRB cases?',
    ],
};

const QUICK_PROMPT_ICONS = [SearchIcon, CircleAlert, CircleCheck, DownloadIcon];

function getQuickPrompts(role) {
    const key = role === 'quality_rep' ? 'me' : role;
    const prompts =
        QUICK_PROMPTS_BY_ROLE[key] || QUICK_PROMPTS_BY_ROLE.viewer;
    return prompts.map((label, index) => {
        const Icon = QUICK_PROMPT_ICONS[index % QUICK_PROMPT_ICONS.length];
        return {
            key: `quick-${key || 'viewer'}-${index}`,
            icon: <Icon size={14} />,
            label,
        };
    });
}

const GREETING =
    'Hi there, I am SOPMOD, your read-only Quality Matrix assistant. Ask me about modules, solutions, action items, submissions, View 3 decisions, or XRB cases - I answer from the current data files and cannot edit or submit data.';

const GREETING_MSG = {
    key: 'greeting',
    role: 'assistant',
    content: GREETING,
};

function loadThread(storageKey) {
    try {
        const raw = window.localStorage.getItem(storageKey);
        if (!raw) return null;
        const saved = JSON.parse(raw);
        if (!Array.isArray(saved)) return null;
        const restored = saved
            .filter(
                (item) =>
                    item &&
                    typeof item.content === 'string' &&
                    (item.role === 'user' || item.role === 'assistant')
            )
            .slice(-40);
        return restored.length ? restored : null;
    } catch {
        return null;
    }
}

function maxKeyNumber(list) {
    let max = 0;
    for (const item of list) {
        const match = /^msg-(\d+)$/.exec(String(item?.key || ''));
        if (match) max = Math.max(max, Number(match[1]));
    }
    return max;
}

const darkPalette = {
    aiBubbleBg: '#262733',
    aiBubbleColor: '#f4f3f5',
    aiBubbleBorder: '1px solid rgba(255, 255, 255, 0.08)',
    aiAvatarBg: '#ffeba7',
    aiAvatarColor: '#102770',
    userBubbleBg: '#ffeba7',
    userBubbleColor: '#102770',
    userAvatarBg: '#102770',
    userAvatarColor: '#ffeba7',
    userAvatarBorder: '1px solid rgba(255, 235, 167, 0.4)',
    pillBorder: '1px solid rgba(255, 235, 167, 0.35)',
    pillBg: 'rgba(255, 235, 167, 0.06)',
    pillColor: '#ffeba7',
    handoffBorder: '1px solid rgba(255, 255, 255, 0.12)',
    handoffBg: 'rgba(16, 39, 112, 0.35)',
    handoffColor: '#c4c3ca',
    handoffAccent: '#ffeba7',
    followupBorder: '1px solid rgba(255, 235, 167, 0.28)',
    followupBg: 'rgba(255, 235, 167, 0.06)',
    followupColor: '#ffeba7',
    containerBg: '#14161f',
    containerBorder: '1px solid rgba(255, 255, 255, 0.08)',
    containerShadow: '0 18px 45px rgba(9, 12, 24, 0.35)',
    headerBg: 'linear-gradient(160deg, #1b2b62 0%, #102770 52%, #0c2056 100%)',
    headerBorder: '1px solid rgba(255, 235, 167, 0.18)',
    titleColor: '#f4f3f5',
    subtitleColor: 'rgba(244, 243, 245, 0.72)',
    clearBorder: '1px solid rgba(255, 235, 167, 0.35)',
    clearBg: 'rgba(255, 235, 167, 0.08)',
    clearColor: '#ffeba7',
    healthBg: 'rgba(255, 196, 0, 0.12)',
    healthColor: '#ffd666',
    healthBorder: '1px solid rgba(255, 196, 0, 0.25)',
    promptsBg: '#171923',
    promptsBorder: '1px solid rgba(255, 255, 255, 0.06)',
    promptItemBg: 'rgba(255, 235, 167, 0.06)',
    promptItemBorder: '1px solid rgba(255, 235, 167, 0.28)',
    promptItemColor: '#ffeba7',
    composerBg: '#1b1c26',
    composerBorder: '1px solid rgba(255, 255, 255, 0.08)',
    disclaimerColor: '#9b9aab',
};

const lightPalette = {
    aiBubbleBg: '#FFFFFF',
    aiBubbleColor: '#17253F',
    aiBubbleBorder: '1px solid #D5E0EB',
    aiAvatarBg: '#E4EBF2',
    aiAvatarColor: '#004A86',
    userBubbleBg: '#0068B5',
    userBubbleColor: '#FFFFFF',
    userAvatarBg: '#004A86',
    userAvatarColor: '#FFFFFF',
    userAvatarBorder: '1px solid #0068B5',
    pillBorder: '1px solid #9CC2DF',
    pillBg: '#EAF3FB',
    pillColor: '#00518A',
    handoffBorder: '1px solid #BFD7EA',
    handoffBg: '#EEF5FB',
    handoffColor: '#334155',
    handoffAccent: '#00518A',
    followupBorder: '1px solid #9CC2DF',
    followupBg: '#EAF3FB',
    followupColor: '#00518A',
    containerBg: '#F5F7FA',
    containerBorder: '1px solid #CBD5E1',
    containerShadow: '0 10px 28px rgba(15, 23, 42, 0.08)',
    headerBg: 'linear-gradient(160deg, #0068B5 0%, #004A86 65%, #003865 100%)',
    headerBorder: '1px solid rgba(0, 74, 134, 0.28)',
    titleColor: '#FFFFFF',
    subtitleColor: 'rgba(255, 255, 255, 0.84)',
    clearBorder: '1px solid rgba(255, 255, 255, 0.45)',
    clearBg: 'rgba(255, 255, 255, 0.14)',
    clearColor: '#FFFFFF',
    healthBg: '#F9EBD0',
    healthColor: '#62380E',
    healthBorder: '1px solid #E6C68B',
    promptsBg: '#EDF3F8',
    promptsBorder: '1px solid #D5E0EB',
    promptItemBg: '#FFFFFF',
    promptItemBorder: '1px solid #9CC2DF',
    promptItemColor: '#00518A',
    composerBg: '#FFFFFF',
    composerBorder: '1px solid #D5E0EB',
    disclaimerColor: '#5F6F86',
};

function getRoleConfig(palette) {
    return {
    ai: {
        placement: 'start',
        variant: 'filled',
        avatar: (
            <Avatar
                size={40}
                src="/SOP.jpg"
                alt="SOPMOD"
                style={{
                    backgroundColor: palette.aiAvatarBg,
                    color: palette.aiAvatarColor,
                }}
            />
        ),
        styles: {
            content: {
                background: palette.aiBubbleBg,
                color: palette.aiBubbleColor,
                border: palette.aiBubbleBorder,
            },
        },
    },
    user: {
        placement: 'end',
        variant: 'filled',
        avatar: (
            <Avatar
                size={40}
                style={{
                    backgroundColor: palette.userAvatarBg,
                    color: palette.userAvatarColor,
                    border: palette.userAvatarBorder,
                }}
                icon={<UserIcon size={20} />}
            />
        ),
        styles: {
            content: {
                background: palette.userBubbleBg,
                color: palette.userBubbleColor,
                fontWeight: 500,
            },
        },
    },
    };
}

function CitationPills({ citations, palette }) {
    if (!citations?.length) return null;
    const pillStyle = {
        fontSize: 12,
        padding: '2px 10px',
        borderRadius: 999,
        border: palette.pillBorder,
        color: palette.pillColor,
        background: palette.pillBg,
        textDecoration: 'none',
    };
    return (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
            {citations.map((item, index) => {
                const label = item.label || item.id || item.source;
                const key = `${item.source}-${item.id}-${index}`;
                return item.route ? (
                    <Link key={key} to={item.route} style={pillStyle}>
                        {label}
                    </Link>
                ) : (
                    <span key={key} style={pillStyle}>
                        {label}
                    </span>
                );
            })}
        </div>
    );
}

function HandoffCard({ handoff, palette }) {
    if (!handoff) return null;
    const owners = handoff.owners?.length ? ` - ${handoff.owners.join(', ')}` : '';
    return (
        <div
            style={{
                marginTop: 10,
                padding: '8px 10px',
                borderRadius: 8,
                border: palette.handoffBorder,
                background: palette.handoffBg,
                fontSize: 12,
                color: palette.handoffColor,
            }}
        >
            <div style={{ color: palette.handoffAccent, marginBottom: 4 }}>
                Next step{owners}
            </div>
            {handoff.context_summary ? (
                <div style={{ whiteSpace: 'pre-wrap' }}>
                    {handoff.context_summary}
                </div>
            ) : null}
            {handoff.route ? (
                <div style={{ marginTop: 6 }}>
                    <Link
                        to={handoff.route}
                        style={{ color: palette.handoffAccent }}
                    >
                        {handoff.route_label || 'Open in TheMatrix'}
                    </Link>
                </div>
            ) : null}
        </div>
    );
}

function FollowupChips({ followups, onPick, palette }) {
    if (!followups?.length) return null;
    return (
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6, marginTop: 8 }}>
            {followups.map((text) => (
                <button
                    key={text}
                    type="button"
                    onClick={() => onPick(text)}
                    style={{
                        fontSize: 12,
                        padding: '4px 12px',
                        borderRadius: 999,
                        border: palette.followupBorder,
                        background: palette.followupBg,
                        color: palette.followupColor,
                        cursor: 'pointer',
                    }}
                >
                    {text}
                </button>
            ))}
        </div>
    );
}

export default function ChatAIPage() {
    const { theme, fontScale } = useTheme();
    const { user, role } = useAuth();
    const { data: health, isError: healthError } = useGetChatHealthQuery();
    const isLight = theme === 'intel-light';
    const palette = isLight ? lightPalette : darkPalette;
    const activeChatTheme = isLight ? lightChatTheme : darkChatTheme;
    const roleConfig = useMemo(() => getRoleConfig(palette), [palette]);
    const storageKey = `qm_chat_thread_v1:${user?.username || 'anon'}`;
    const [messages, setMessages] = useState(
        () => loadThread(storageKey) || [GREETING_MSG]
    );
    const [input, setInput] = useState('');
    const [sendChatMessage, { isLoading: loading }] =
        useSendChatMessageMutation();
    const counter = useRef(maxKeyNumber(messages));
    const quickPrompts = getQuickPrompts(role);
    const showHealthBanner =
        healthError ||
        (health &&
            (health.nyra_api_key_configured === false ||
                health.nyra_services_installed === false));

    useEffect(() => {
        try {
            const toSave = messages
                .filter((message) => message.key !== 'greeting')
                .slice(-40);
            if (toSave.length) {
                window.localStorage.setItem(storageKey, JSON.stringify(toSave));
            } else {
                window.localStorage.removeItem(storageKey);
            }
        } catch {
            // storage may be full or blocked; the thread just is not persisted
        }
    }, [messages, storageKey]);

    const clearChat = () => {
        try {
            window.localStorage.removeItem(storageKey);
        } catch {
            // ignore storage errors
        }
        counter.current = 0;
        setMessages([GREETING_MSG]);
    };

    const nextKey = () => {
        counter.current += 1;
        return `msg-${counter.current}`;
    };

    const history = useMemo(
        () =>
            messages
                .filter((message) => message.key !== 'greeting')
                .map(({ role, content }) => ({
                    role: role === 'user' ? 'user' : 'assistant',
                    content,
                })),
        [messages],
    );

    const send = async (text) => {
        const value = (typeof text === 'string' ? text : input).trim();
        if (!value || loading) return;

        const priorHistory = history;
        setMessages((prev) => [
            ...prev,
            { key: nextKey(), role: 'user', content: value },
        ]);
        setInput('');

        try {
            const data = await sendChatMessage({
                message: value,
                history: priorHistory,
            }).unwrap();
            setMessages((prev) => [
                ...prev,
                {
                    key: nextKey(),
                    role: 'assistant',
                    content: data.answer || 'No answer returned from the bot.',
                    citations: data.citations || [],
                    followups: data.followups || [],
                    handoff: data.handoff || null,
                },
            ]);
        } catch (error) {
            setMessages((prev) => [
                ...prev,
                {
                    key: nextKey(),
                    role: 'assistant',
                    content: `Error: ${error?.data?.detail || error?.data?.message || error?.data || error?.message || 'Chat API failed'}`,
                },
            ]);
        }
    };

    const items = (() => {
        const list = messages.map(({ key, role, content, citations, followups, handoff }) => {
            if (role === 'user') {
                return { key, role: 'user', content };
            }
            const hasMeta =
                (citations && citations.length) ||
                (followups && followups.length) ||
                handoff;
            if (!hasMeta) {
                return { key, role: 'ai', content };
            }
            return {
                key,
                role: 'ai',
                content: (
                    <div>
                        <div style={{ whiteSpace: 'pre-wrap' }}>{content}</div>
                        <CitationPills
                            citations={citations}
                            palette={palette}
                        />
                        <HandoffCard handoff={handoff} palette={palette} />
                        <FollowupChips
                            followups={followups}
                            onPick={send}
                            palette={palette}
                        />
                    </div>
                ),
            };
        });
        if (loading) {
            list.push({
                key: 'loading',
                role: 'ai',
                content: '',
                loading: true,
            });
        }
        return list;
    })();

    return (
        <ConfigProvider
            theme={{
                ...activeChatTheme,
                token: {
                    ...activeChatTheme.token,
                    fontSize: Math.round(14 * Number(fontScale)),
                },
            }}
        >
            <div
                style={{
                    height: 'calc(100vh - 80px)',
                    display: 'flex',
                    flexDirection: 'column',
                    background: palette.containerBg,
                    borderRadius: 16,
                    overflow: 'hidden',
                    border: palette.containerBorder,
                    boxShadow: palette.containerShadow,
                }}
            >
                <header
                    style={{
                        display: 'flex',
                        alignItems: 'center',
                        gap: 14,
                        padding: '18px 22px',
                        background: palette.headerBg,
                        borderBottom: palette.headerBorder,
                    }}
                >
                    <div
                        style={{
                            width: 72,
                            height: 72,
                            display: 'grid',
                            placeItems: 'center',
                            overflow: 'hidden',
                            flexShrink: 0,
                            background: '#FFFFFF',
                            borderRadius: 12,
                            border: isLight
                                ? '1px solid #D5E0EB'
                                : '1px solid rgba(255, 255, 255, 0.12)',
                        }}
                    >
                        <img
                            src="/SOP-bot.gif"
                            alt=""
                            style={{
                                width: '100%',
                                height: '100%',
                                objectFit: 'contain',
                                transform: 'scale(1.35)',
                            }}
                        />
                    </div>
                    <div>
                        <h2
                            style={{
                                margin: 0,
                                fontSize: 20,
                                fontWeight: 600,
                                color: palette.titleColor,
                            }}
                        >
                            Ask SOPMOD
                        </h2>
                        <p
                            style={{
                                margin: '4px 0 0',
                                fontSize: 13,
                                color: palette.subtitleColor,
                            }}
                        >
                            Ask about modules, solutions, action items,
                            submissions, and XRB cases.
                        </p>
                    </div>
                    <button
                        type="button"
                        onClick={clearChat}
                        disabled={loading || messages.length <= 1}
                        style={{
                            marginLeft: 'auto',
                            display: 'flex',
                            alignItems: 'center',
                            gap: 6,
                            padding: '6px 12px',
                            borderRadius: 999,
                            border: palette.clearBorder,
                            background: palette.clearBg,
                            color: palette.clearColor,
                            fontSize: 13,
                            cursor: 'pointer',
                            opacity:
                                loading || messages.length <= 1 ? 0.5 : 1,
                        }}
                    >
                        <RotateCcw size={14} />
                        Clear chat
                    </button>
                </header>

                {showHealthBanner ? (
                    <div
                        style={{
                            padding: '8px 18px',
                            background: palette.healthBg,
                            color: palette.healthColor,
                            fontSize: 12,
                            borderBottom: palette.healthBorder,
                        }}
                    >
                        {healthError
                            ? 'Chat backend is unreachable - answers may not load.'
                            : 'Chat AI is not fully configured on the server (NYRA key/service missing). Read-only scope replies still work.'}
                    </div>
                ) : null}

                <div
                    style={{
                        padding: '12px 18px',
                        borderBottom: palette.promptsBorder,
                        background: palette.promptsBg,
                    }}
                >
                    <Prompts
                        items={quickPrompts}
                        wrap
                        onItemClick={({ data }) =>
                            setInput(String(data.label))
                        }
                        styles={{
                            list: { gap: 8 },
                            item: {
                                background: palette.promptItemBg,
                                border: palette.promptItemBorder,
                                color: palette.promptItemColor,
                                borderRadius: 999,
                                padding: '6px 14px',
                                fontSize: 13,
                                cursor: 'pointer',
                            },
                        }}
                    />
                </div>

                <Bubble.List
                    autoScroll
                    role={roleConfig}
                    items={items}
                    style={{
                        flex: 1,
                        minHeight: 0,
                        overflowY: 'auto',
                        padding: '20px 22px',
                    }}
                />

                <div
                    style={{
                        padding: '14px 22px 10px',
                        borderTop: palette.composerBorder,
                        background: palette.composerBg,
                    }}
                >
                    <Sender
                        value={input}
                        onChange={setInput}
                        onSubmit={send}
                        loading={loading}
                        placeholder="Type a message. Press Enter to send, Shift + Enter for a new line."
                        autoSize={{ minRows: 1, maxRows: 6 }}
                    />
                    <p
                        style={{
                            margin: '8px 2px 0',
                            fontSize: 12,
                            color: palette.disclaimerColor,
                        }}
                    >
                        Read-only assistant grounded in live CSV files
                        (XRB refreshes hourly).
                    </p>
                </div>
            </div>
        </ConfigProvider>
    );
}
