import axios from 'axios';

import { config } from '../config/env.js';
import { forwardRequest } from '../utils/forwardRequest.js';

const SSO_FLOW_COOKIE = 'qm_sso_flow';
const SSO_FLOW_PATH = '/api/auth/sso';
const SSO_FLOW_MAX_AGE = 600000;
const MICROSOFT_LOGIN_PREFIX = 'https://login.microsoftonline.com/';
const SAFE_NEXT_PATTERN = /^\/(?![/\\])[A-Za-z0-9\-._~/?=&%#]*$/;
const SSO_ERROR_CODES = new Set([
    'sso_disabled',
    'sso_failed',
    'sso_state_invalid',
    'sso_ambiguous_email',
    'account_pending',
    'account_disabled',
    'sso_request_created',
]);
const SSO_CALLBACK_PARAM_KEYS = [
    'code',
    'state',
    'session_state',
    'error',
    'error_description',
    'client_info',
];

function cookieOptions() {
    return {
        httpOnly: true,
        sameSite: 'strict',
        secure: config.cookieSecure,
        path: '/',
    };
}

function sendForwardError(res, error) {
    const status = error.response?.status;
    if (!status || status >= 500) {
        console.error('Backend auth proxy request failed:', error);
        return res
            .status(502)
            .json({ code: 'proxy_error', message: 'Backend unavailable' });
    }
    return res.status(status).json(error.response.data);
}

function ssoFlowCookieOptions() {
    return {
        httpOnly: true,
        sameSite: 'lax',
        secure: config.cookieSecure,
        path: SSO_FLOW_PATH,
    };
}

function safeNext(value) {
    if (
        typeof value === 'string' &&
        value.length <= 512 &&
        SAFE_NEXT_PATTERN.test(value) &&
        !value.startsWith('/api')
    ) {
        return value;
    }
    return '/';
}

function ssoErrorCode(error) {
    const code = error?.response?.data?.detail?.code;
    return typeof code === 'string' && SSO_ERROR_CODES.has(code)
        ? code
        : 'sso_failed';
}

function redirectSsoError(res, code) {
    return res.redirect(302, `/login?sso_error=${encodeURIComponent(code)}`);
}

async function forwardJson(req, res, path, status = 200) {
    try {
        const result = await forwardRequest(path, req);
        return res.status(status).json(result);
    } catch (error) {
        return sendForwardError(res, error);
    }
}

export async function login(req, res) {
    try {
        const result = await forwardRequest('/auth/login', req);
        const maxAge = Math.max(
            0,
            new Date(result.expires_at).getTime() - Date.now(),
        );
        res.cookie('qm_token', result.token, {
            ...cookieOptions(),
            maxAge,
        });
        return res.json({ user: result.user, expires_at: result.expires_at });
    } catch (error) {
        return sendForwardError(res, error);
    }
}

export async function guest(req, res) {
    try {
        const result = await forwardRequest('/auth/guest', req);
        const maxAge = Math.max(
            0,
            new Date(result.expires_at).getTime() - Date.now(),
        );
        res.cookie('qm_token', result.token, {
            ...cookieOptions(),
            maxAge,
        });
        return res.json({ user: result.user, expires_at: result.expires_at });
    } catch (error) {
        return sendForwardError(res, error);
    }
}

export async function ssoConfig(req, res) {
    try {
        const result = await forwardRequest('/auth/sso/config', req);
        return res.json(result);
    } catch {
        return res.json({ enabled: false });
    }
}

export async function ssoStart(req, res) {
    try {
        const response = await axios.get(
            `${config.djangoBaseUrl}/auth/sso/start`,
            {
                params: { next: safeNext(req.query?.next) },
                proxy: false,
                timeout: 15000,
            },
        );
        const authUrl = response.data?.auth_url;
        const flowToken = response.data?.flow_token;
        if (
            typeof authUrl !== 'string' ||
            !authUrl.startsWith(MICROSOFT_LOGIN_PREFIX) ||
            typeof flowToken !== 'string' ||
            !flowToken
        ) {
            return redirectSsoError(res, 'sso_failed');
        }
        res.cookie(SSO_FLOW_COOKIE, flowToken, {
            ...ssoFlowCookieOptions(),
            maxAge: SSO_FLOW_MAX_AGE,
        });
        return res.redirect(302, authUrl);
    } catch (error) {
        if (!error.response || error.response.status >= 500) {
            console.error('SSO start request failed:', error?.message || error);
        }
        return redirectSsoError(res, ssoErrorCode(error));
    }
}

export async function ssoCallback(req, res) {
    const flow = req.cookies?.[SSO_FLOW_COOKIE];
    res.clearCookie(SSO_FLOW_COOKIE, ssoFlowCookieOptions());
    if (typeof flow !== 'string' || !flow) {
        return redirectSsoError(res, 'sso_state_invalid');
    }
    const params = {};
    for (const key of SSO_CALLBACK_PARAM_KEYS) {
        const value = req.query?.[key];
        if (typeof value === 'string') {
            params[key] = value;
        }
    }
    try {
        const response = await axios.post(
            `${config.djangoBaseUrl}/auth/sso/callback`,
            { flow_token: flow, params },
            {
                proxy: false,
                timeout: 20000,
                headers: {
                    'Content-Type': 'application/json',
                    Accept: 'application/json',
                    ...(req.ip ? { 'X-Forwarded-For': req.ip } : {}),
                },
            },
        );
        const result = response.data || {};
        if (typeof result.token !== 'string' || !result.token) {
            return redirectSsoError(res, 'sso_failed');
        }
        const maxAge = Math.max(
            0,
            new Date(result.expires_at).getTime() - Date.now(),
        );
        res.cookie('qm_token', result.token, {
            ...cookieOptions(),
            maxAge,
        });
        return res.redirect(302, safeNext(result.next));
    } catch (error) {
        const status = error.response?.status;
        if (!status || status >= 500) {
            console.error('SSO callback request failed:', error?.message || error);
        }
        return redirectSsoError(res, ssoErrorCode(error));
    }
}

export function logout(req, res) {
    res.clearCookie('qm_token', cookieOptions());
    return res.status(204).end();
}

export function requestAccount(req, res) {
    return forwardJson(req, res, '/auth/request-account', 201);
}

export function changePassword(req, res) {
    return forwardJson(req, res, '/auth/change-password');
}

export async function getMe(req, res) {
    try {
        const result = await forwardRequest('/auth/me', req);
        return res.json(result);
    } catch (error) {
        if (error.response?.status === 401) {
            res.clearCookie('qm_token', cookieOptions());
        }
        return sendForwardError(res, error);
    }
}

export function getUsers(req, res) {
    return forwardJson(req, res, '/auth/users');
}

export function getUsersMeta(req, res) {
    return forwardJson(req, res, '/auth/users/meta');
}

export function approveUser(req, res) {
    const username = encodeURIComponent(req.params.username);
    return forwardJson(req, res, `/auth/users/${username}/approve`);
}

export function rejectUser(req, res) {
    const username = encodeURIComponent(req.params.username);
    return forwardJson(req, res, `/auth/users/${username}/reject`);
}

export function disableUser(req, res) {
    const username = encodeURIComponent(req.params.username);
    return forwardJson(req, res, `/auth/users/${username}/disable`);
}

export function changeUserRole(req, res) {
    const username = encodeURIComponent(req.params.username);
    return forwardJson(req, res, `/auth/users/${username}/role`);
}
