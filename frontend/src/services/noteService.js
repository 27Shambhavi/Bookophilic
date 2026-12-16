import apiClient from './apiClient';

const noteService = {
  async getNotes() {
    const response = await apiClient.get('/notes/');
    return response.data;
  },

  async getBookNotes(bookId) {
    const response = await apiClient.get(`/notes/book/${bookId}`);
    return response.data;
  },

  async createNote(bookId, content, pageNumber) {
    const response = await apiClient.post('/notes/', {
      book_id: bookId,
      content,
      page_number: pageNumber,
    });
    return response.data;
  },

  async updateNote(id, content, pageNumber) {
    const response = await apiClient.put(`/notes/${id}`, {
      content,
      page_number: pageNumber,
    });
    return response.data;
  },

  async deleteNote(id) {
    const response = await apiClient.delete(`/notes/${id}`);
    return response.data;
  },

  async summarizeNotes(bookId) {
    const response = await apiClient.post(`/notes/book/${bookId}/summarize`, {});
    return response.data;
  },

  async generateReflections(bookId) {
    const response = await apiClient.post(`/notes/book/${bookId}/reflect`, {});
    return response.data;
  },

  async getActionPoints(text) {
    const response = await apiClient.post('/notes/action-points', { text });
    return response.data;
  },

  async getQuiz(text) {
    const response = await apiClient.post('/notes/quiz', { text });
    return response.data;
  },

  async getSingleSummary(text) {
    const response = await apiClient.post('/notes/summarize-single', { text });
    return response.data;
  },

  async semanticSearch(query) {
    const response = await apiClient.get('/notes/semantic-search', {
      params: { query },
    });
    return response.data;
  },
};

export default noteService;
