import axios from 'axios';

export const API_URL =
  import.meta.env.VITE_API_URL ||
  (typeof window !== 'undefined' &&
  (window.location.hostname === 'localhost' || window.location.hostname === '127.0.0.1')
    ? 'http://localhost:8000/api'
    : 'https://bookophilic.onrender.com/api');

const PUBLIC_AUTH_PATHS = [
  '/auth/login',
  '/auth/register',
  '/auth/forgot-password',
  '/auth/verify-otp',
  '/auth/reset-password',
];

const apiClient = axios.create({
  baseURL: API_URL,
  timeout: 30000,
});

apiClient.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers = config.headers || {};
    if (!config.headers.Authorization) {
      config.headers.Authorization = `Bearer ${token}`;
    }
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error.response?.status;
    const reqUrl = error.config?.url || '';
    const hadAuthHeader = Boolean(error.config?.headers?.Authorization);
    const isPublicAuth = PUBLIC_AUTH_PATHS.some((p) => reqUrl.includes(p));

    // Only clear token & log out on a genuine 401 from a token-protected request.
    // Network errors, 500s, 502/503s, and timeouts keep the user's session intact.
    if (status === 401 && hadAuthHeader && !isPublicAuth) {
      localStorage.removeItem('token');
      if (typeof window !== 'undefined') {
        window.dispatchEvent(new Event('auth_expired'));
        if (!['/login', '/register'].includes(window.location.pathname)) {
          window.location.assign('/login');
        }
      }
    }

    if (error.code === 'ECONNABORTED') {
      error.userMessage = 'Request timed out. The server may be waking up—please retry.';
    } else if (!error.response) {
      error.userMessage = 'Network error: unable to reach the Bookophilic API server.';
    } else {
      error.userMessage =
        error.response?.data?.detail ||
        `Server error (${error.response.status}). Please try again.`;
    }

    return Promise.reject(error);
  }
);

export function getApiErrorMessage(err, fallback = 'Something went wrong. Please try again.') {
  return err?.userMessage || err?.response?.data?.detail || err?.message || fallback;
}

export default apiClient;
