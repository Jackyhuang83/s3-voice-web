/**
 * Production entry: only native Chrome microphone, no test overrides and no
 * credentials. The private same-origin /voice/ws route remains unavailable
 * until P2 security acceptance and independent deployment.
 */
import { mountVoiceUI } from './voice-ui.mjs';
mountVoiceUI();
