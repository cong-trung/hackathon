import express from 'express';
import {
    createAdminWatch,
    deleteAdminWatch,
    getAdminChanges,
    getAdminChangesFeedJson,
    getAdminChangesFeedRss,
    getAdminChangesStats,
    getAdminEntityHistory,
    getAdminWatches,
    exportAdminChangesCsv,
    runAdminDueReminders,
    updateAdminWatch,
} from '../../services/adminService.js';

const router = express.Router();

router.get('/admin/changes', getAdminChanges);
router.get('/admin/changes/stats', getAdminChangesStats);
router.get('/admin/changes/export.csv', exportAdminChangesCsv);
router.get('/admin/changes/entity', getAdminEntityHistory);
router.get('/admin/changes/feed.json', getAdminChangesFeedJson);
router.get('/admin/changes/feed.rss', getAdminChangesFeedRss);
router.post('/admin/reminders/due/run', runAdminDueReminders);
router.get('/admin/watches', getAdminWatches);
router.post('/admin/watches', createAdminWatch);
router.patch('/admin/watches/:watchId', updateAdminWatch);
router.delete('/admin/watches/:watchId', deleteAdminWatch);

export default router;
