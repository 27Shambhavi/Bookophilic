import apiClient, { API_URL } from './apiClient';

const authService = {
  async register(email, password, fullName) {
    const cleanEmail = email.trim().toLowerCase();
    const response = await apiClient.post('/auth/register', {
      email: cleanEmail,
      password,
      full_name: fullName,
    });
    if (response.data && response.data.access_token) {
      localStorage.setItem('token', response.data.access_token);
    }
    return response.data;
  },

  async login(email, password) {
    const cleanEmail = email.trim().toLowerCase();
    const formData = new FormData();
    formData.append('username', cleanEmail);
    formData.append('password', password);

    const response = await apiClient.post('/auth/login', formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
    });

    if (response.data.access_token) {
      localStorage.setItem('token', response.data.access_token);
    }
    return response.data;
  },

  logout() {
    localStorage.removeItem('token');
  },

  getToken() {
    return localStorage.getItem('token');
  },

  getAuthHeaders() {
    const token = this.getToken();
    return token ? { Authorization: `Bearer ${token}` } : {};
  },

  async getMe() {
    const response = await apiClient.get('/auth/me');
    return response.data;
  },

  async getPreferences() {
    const me = await this.getMe();
    return me.preferences;
  },

  async updatePreferences(preferences) {
    const response = await apiClient.put('/auth/preferences', preferences);
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new Event('profile_updated'));
    }
    return response.data;
  },

  async forgotPassword(email) {
    const cleanEmail = email.trim().toLowerCase();
    const response = await apiClient.post('/auth/forgot-password', { email: cleanEmail });
    return response.data;
  },

  async verifyOtp(email, otp) {
    const cleanEmail = email.trim().toLowerCase();
    const response = await apiClient.post('/auth/verify-otp', { email: cleanEmail, otp });
    return response.data;
  },

  async resetPassword(resetToken, newPassword) {
    const response = await apiClient.post('/auth/reset-password', {
      reset_token: resetToken,
      new_password: newPassword,
    });
    return response.data;
  },

  async changePassword(oldPassword, newPassword) {
    const response = await apiClient.put('/auth/change-password', {
      old_password: oldPassword,
      new_password: newPassword,
    });
    return response.data;
  },

  async getReadingSessions() {
    const response = await apiClient.get('/ai/sessions');
    return response.data;
  },
};

export { API_URL };
export default authService;
