import apiClient from './apiClient';

const bookService = {
  async getBooks() {
    const response = await apiClient.get('/books/');
    return response.data;
  },

  async getBook(id) {
    const response = await apiClient.get(`/books/${id}`);
    return response.data;
  },

  async createBook(bookData) {
    const response = await apiClient.post('/books/', bookData);
    return response.data;
  },

  async updateBook(id, bookData) {
    const response = await apiClient.put(`/books/${id}`, bookData);
    return response.data;
  },

  async deleteBook(id) {
    const response = await apiClient.delete(`/books/${id}`);
    return response.data;
  },

  async getGenres() {
    const response = await apiClient.get('/books/genres');
    return response.data;
  },

  async createGenre(name) {
    const response = await apiClient.post('/books/genres', { name });
    return response.data;
  },

  async getComments(bookId) {
    const response = await apiClient.get(`/books/${bookId}/comments`);
    return response.data;
  },

  async createComment(bookId, content) {
    const response = await apiClient.post(`/books/${bookId}/comments`, { content });
    return response.data;
  },
};

export default bookService;
