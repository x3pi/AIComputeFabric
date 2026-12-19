const DEFAULT_BASE_URL = (typeof import.meta !== 'undefined' && import.meta.env?.VITE_API_BASE_URL) || '/api';

export class RestApiClient {
  constructor(baseUrl = DEFAULT_BASE_URL) {
    this.baseUrl = baseUrl;
  }

  async request(endpoint, options = {}) {
    const response = await fetch(`${this.baseUrl}${endpoint}`, {
      ...options,
      headers: {
        'Content-Type': 'application/json',
        ...(options.headers || {}),
      },
    });
    if (!response.ok) {
      throw new Error(`API error ${response.status}: ${response.statusText}`);
    }
    return response.json();
  }

  subscribeSSE(jobId, onEvent, onError) {
    const source = new EventSource(`${this.baseUrl}/cadfabric/v2/jobs/${encodeURIComponent(jobId)}/stream`);
    source.onmessage = (event) => {
      try {
        onEvent(JSON.parse(event.data));
      } catch {
        // Ignore heartbeat frames
      }
    };
    if (onError) source.onerror = onError;
    return () => source.close();
  }

  connectWebSocket(path, onMessage, onClose) {
    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const ws = new WebSocket(`${protocol}//${window.location.host}${this.baseUrl}${path}`);
    ws.onmessage = (event) => {
      try {
        onMessage(JSON.parse(event.data));
      } catch {
        onMessage(event.data);
      }
    };
    if (onClose) ws.onclose = onClose;
    return ws;
  }
}

export const apiClient = new RestApiClient();
