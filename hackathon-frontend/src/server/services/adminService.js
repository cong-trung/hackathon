import axios from 'axios';
import { pipeline } from 'stream';

import { config } from '../config/env.js';
import {
    forwardRequest,
    getAuthorizationHeader,
} from '../utils/forwardRequest.js';
import { parseError } from '../utils/parseError.js';

export const getAdminChanges = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/changes', req);
        res.json(result);
    } catch (error) {
        console.error('Error fetching admin changes:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const getAdminChangesStats = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/changes/stats', req);
        res.json(result);
    } catch (error) {
        console.error('Error fetching admin change stats:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const exportAdminChangesCsv = async (req, res) => {
    try {
        const queryString = new URLSearchParams(req.query).toString();
        const authorization = getAuthorizationHeader(req);
        const response = await axios({
            method: 'GET',
            url: `${config.djangoBaseUrl}/admin/changes/export.csv${
                queryString ? `?${queryString}` : ''
            }`,
            headers: authorization ? { Authorization: authorization } : {},
            responseType: 'stream',
            proxy: false,
            validateStatus: () => true,
        });

        res.status(response.status);
        res.setHeader('Cache-Control', 'no-store');
        for (const header of ['content-type', 'content-disposition']) {
            const value = response.headers[header];
            if (value) res.setHeader(header, value);
        }
        pipeline(response.data, res, (error) => {
            if (error) console.error('Error streaming admin changes CSV:', error);
        });
    } catch (error) {
        console.error('Error exporting admin changes CSV:', error);
        res.status(502).json({ code: 'proxy_error', message: 'Backend unavailable' });
    }
};

export const getAdminEntityHistory = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/changes/entity', req);
        res.json(result);
    } catch (error) {
        console.error('Error fetching admin entity history:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const getAdminChangesFeedJson = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/changes/feed.json', req);
        res.json(result);
    } catch (error) {
        console.error('Error fetching admin change JSON feed:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const getAdminChangesFeedRss = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/changes/feed.rss', req);
        res.type('application/rss+xml; charset=utf-8').send(result);
    } catch (error) {
        console.error('Error fetching admin change RSS feed:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const runAdminDueReminders = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/reminders/due/run', req);
        res.json(result);
    } catch (error) {
        console.error('Error running due reminders:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const getAdminWatches = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/watches', req);
        res.json(result);
    } catch (error) {
        console.error('Error fetching admin watches:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const createAdminWatch = async (req, res) => {
    try {
        const result = await forwardRequest('/admin/watches', req);
        res.status(201).json(result);
    } catch (error) {
        console.error('Error creating admin watch:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const updateAdminWatch = async (req, res) => {
    try {
        const result = await forwardRequest(
            `/admin/watches/${encodeURIComponent(req.params.watchId)}`,
            req,
        );
        res.json(result);
    } catch (error) {
        console.error('Error updating admin watch:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};

export const deleteAdminWatch = async (req, res) => {
    try {
        await forwardRequest(
            `/admin/watches/${encodeURIComponent(req.params.watchId)}`,
            req,
        );
        res.status(204).end();
    } catch (error) {
        console.error('Error deleting admin watch:', error);
        const parsedError = parseError(error);
        res.status(parsedError.status).json(parsedError.body);
    }
};
