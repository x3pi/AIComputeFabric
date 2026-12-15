/**
 * Central Backend Mode Configuration (Mock vs Live).
 * Switch between Mock Demo Engine and real Live Backend via ONE variable:
 *   VITE_BACKEND_MODE="mock"  (default — 0 external AI API calls, LocalStorage persistence)
 *   VITE_BACKEND_MODE="live"  (connects directly to real REST /api/* backend without changing UI)
 */
const RAW_ENV_MODE =
  (typeof import.meta !== 'undefined' && import.meta.env && import.meta.env.VITE_BACKEND_MODE) ||
  'live';

let activeBackendMode = String(RAW_ENV_MODE).trim().toLowerCase() === 'mock' ? 'mock' : 'live';

export const APP_CONFIG = {
  get backendMode() {
    return activeBackendMode;
  },
  defaultBackendMode: activeBackendMode,
  storagePrefix: 'ai_architect_mock_v1',
};

export function isMockBackendMode() {
  return activeBackendMode === 'mock';
}

export function isLiveBackendMode() {
  return activeBackendMode === 'live';
}

/**
 * Allows switching Mock/Live mode programmatically (e.g., automated tests or runtime toggle)
 * without modifying any UI components.
 */
export function setBackendMode(mode) {
  activeBackendMode = String(mode || '').trim().toLowerCase() === 'live' ? 'live' : 'mock';
  return activeBackendMode;
}
