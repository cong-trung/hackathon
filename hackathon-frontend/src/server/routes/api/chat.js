import express from 'express';
import { getChatHealth, sendChatMessage } from '../../services/chatService.js';

const router = express.Router();

router.post('/chat', sendChatMessage);
router.get('/chat/health', getChatHealth);

export default router;
