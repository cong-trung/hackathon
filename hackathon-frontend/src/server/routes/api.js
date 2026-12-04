import express from 'express';

import healthRouter from './api/health.js';
import tiRouter from './api/ti.js';
import pdoRouter from './api/pdo.js';
import solutionsRouter from './api/solutions.js';
import pdSolutionsRouter from './api/pdSolutions.js';
import glMqrRouter from './api/glMqr.js';
import chatRouter from './api/chat.js';
import authRouter from './api/auth.js';
import adminRouter from './api/admin.js';
import {
    getPypcsModules,
    getPypcsQuestions,
    updatePypcsQuestionDescription,
    getPypcsVisibleQuestions,
    getPypcsSubmissions,
    getPypcsSubmissionsMeta,
    getPypcsSubmissionDetail,
    getPypcsSubmissionHistory,
    deletePypcsSubmission,
    duplicatePypcsSubmission,
    setPypcsSubmissionMeReview,
    submitPypcsMatrixSubmission,
    previewPypcsMatrixSubmissionMail,
    getPypcsActionItems,
    getPypcsActionItemsMeta,
    getPypcsActionItemOptions,
    createPypcsActionItem,
    updatePypcsActionItem,
    deletePypcsActionItem,
    getPypcsProductActionMatrix,
    getPypcsProductActionMatrixMeta,
    getPypcsProductActionMatrixRow,
    updatePypcsProductActionMatrixRow,
    uploadPypcsProductActionMatrixEvidence,
    exportPypcsProductActionMatrix,
    getPypcsOptionReview,
    getPypcsOptionReviewMeta,
    postPypcsOptionReviewDecision,
} from '../services/pypcsService.js';

const router = express.Router();

// Middleware to parse JSON bodies
router.use(express.json({ limit: '35mb' }));

// Mount routers for each service
router.use(healthRouter);
router.use(tiRouter);
router.use(pdoRouter);
router.use(solutionsRouter);
router.use(pdSolutionsRouter);
router.use(glMqrRouter);
router.use(chatRouter);
router.use(authRouter);
router.use(adminRouter);
router.get('/pypcs/modules', getPypcsModules);
router.get('/pypcs/questions', getPypcsQuestions);
router.patch('/pypcs/questions/:questionId', updatePypcsQuestionDescription);
router.post('/pypcs/visible-questions', getPypcsVisibleQuestions);
router.get('/pypcs/submissions', getPypcsSubmissions);
router.get('/pypcs/submissions/meta', getPypcsSubmissionsMeta);
router.get('/pypcs/submissions/:submissionId/history', getPypcsSubmissionHistory);
router.get('/pypcs/submissions/:submissionId', getPypcsSubmissionDetail);
router.delete('/pypcs/submissions/:submissionId', deletePypcsSubmission);
router.post('/pypcs/submissions/:submissionId/duplicate', duplicatePypcsSubmission);
router.post('/pypcs/submissions/:submissionId/me-review', setPypcsSubmissionMeReview);
router.post('/pypcs/matrix-submission', submitPypcsMatrixSubmission);
router.post('/pypcs/matrix-submission/mail-preview', previewPypcsMatrixSubmissionMail);
router.get('/pypcs/option-review/meta', getPypcsOptionReviewMeta);
router.get('/pypcs/option-review', getPypcsOptionReview);
router.post('/pypcs/option-review/decision', postPypcsOptionReviewDecision);
router.get('/pypcs/action-items/options', getPypcsActionItemOptions);
router.get('/pypcs/action-items/meta', getPypcsActionItemsMeta);
router.get('/pypcs/action-items', getPypcsActionItems);
router.post('/pypcs/action-items', createPypcsActionItem);
router.put('/pypcs/action-items/:nbr', updatePypcsActionItem);
router.delete('/pypcs/action-items/:nbr', deletePypcsActionItem);
router.get('/pypcs/product-action-matrix/export', exportPypcsProductActionMatrix);
router.get('/pypcs/product-action-matrix/meta', getPypcsProductActionMatrixMeta);
router.get('/pypcs/product-action-matrix/row', getPypcsProductActionMatrixRow);
router.get('/pypcs/product-action-matrix', getPypcsProductActionMatrix);
router.put('/pypcs/product-action-matrix/rows', updatePypcsProductActionMatrixRow);
router.post('/pypcs/product-action-matrix/evidence', uploadPypcsProductActionMatrixEvidence);
export default router;
