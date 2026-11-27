import express from 'express';
import {
    getAdminChanges,
    getAdminChangesStats,
    exportAdminChangesCsv,
} from '../../services/adminService.js';

const router = express.Router();

router.get('/admin/changes', getAdminChanges);
router.get('/admin/changes/stats', getAdminChangesStats);
router.get('/admin/changes/export.csv', exportAdminChangesCsv);

export default router;
