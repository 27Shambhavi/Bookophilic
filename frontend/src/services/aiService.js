import apiClient from './apiClient';

const aiService = {
  async getHealth() {
    const response = await apiClient.get('/health', { timeout: 8000 });
    return response.data;
  },

  // Flashcards APIs
  async getFlashcards() {
    const response = await apiClient.get('/flashcards/');
    return response.data;
  },

  async getBookFlashcards(bookId) {
    const response = await apiClient.get(`/flashcards/book/${bookId}`);
    return response.data;
  },

  async getDueFlashcards() {
    const response = await apiClient.get('/flashcards/due');
    return response.data;
  },

  async createFlashcard(bookId, question, answer, difficulty = 'medium') {
    const response = await apiClient.post('/flashcards/', {
      book_id: bookId,
      question,
      answer,
      difficulty,
    });
    return response.data;
  },

  async generateFlashcards(bookId, textContent, count = 5) {
    const response = await apiClient.post('/flashcards/generate', {
      book_id: bookId,
      text_content: textContent,
      count,
    });
    return response.data;
  },

  async submitReview(flashcardId, rating) {
    const response = await apiClient.post('/flashcards/review', {
      flashcard_id: flashcardId,
      rating,
    });
    return response.data;
  },

  // Recommendations APIs
  async getRecommendations() {
    const response = await apiClient.get('/recommendations/');
    return response.data;
  },

  async generateRecommendations() {
    const response = await apiClient.post('/recommendations/generate', {});
    return response.data;
  },

  // Sentiment and Themes
  async analyzeSentiment(text) {
    const response = await apiClient.post('/ai/sentiment', { text });
    return response.data;
  },

  async analyzeTheme(text) {
    const response = await apiClient.post('/ai/theme', { text });
    return response.data;
  },

  async getReadingCoachingInsights(mentor = 'Socrates') {
    const response = await apiClient.get('/ai/insights', {
      params: { mentor },
    });
    return response.data;
  },

  // Reading Tracker Sessions
  async startReadingSession(bookId) {
    const response = await apiClient.post('/ai/session/start', { book_id: bookId });
    return response.data;
  },

  async endReadingSession(sessionId, pagesRead, notesTaken) {
    const response = await apiClient.post(`/ai/session/end/${sessionId}`, {
      pages_read: pagesRead,
      notes_taken: notesTaken,
    });
    return response.data;
  },

  // Personal RAG & PDF upload
  async queryRag(query, bookId = null) {
    const payload = { query };
    if (bookId) {
      payload.book_id = bookId;
    }
    const response = await apiClient.post('/ai/rag', payload);
    return response.data;
  },

  // Agentic RAG & Web RAG
  async queryAgenticRag(query, { chatHistory = [], bookId = null, mentor = null, url = null } = {}) {
    const payload = {
      query,
      chat_history: chatHistory.map((m) => ({ role: m.role, content: m.content })),
    };
    if (bookId) payload.book_id = bookId;
    if (mentor) payload.mentor = mentor;
    if (url) payload.url = url;

    const response = await apiClient.post('/ai/agentic-rag', payload, { timeout: 45000 });
    return response.data;
  },

  async ingestWebUrl(url) {
    const response = await apiClient.post('/ai/web-rag/ingest', { url });
    return response.data;
  },

  async getWebSources() {
    const response = await apiClient.get('/ai/web-rag/sources');
    return response.data;
  },

  async deleteWebSource(docId) {
    const response = await apiClient.delete(`/ai/web-rag/sources/${encodeURIComponent(docId)}`);
    return response.data;
  },

  async uploadBookPdf(bookId, file) {
    const formData = new FormData();
    formData.append('file', file);
    const response = await apiClient.post(`/ai/book/${bookId}/upload-pdf`, formData, {
      headers: {
        'Content-Type': 'multipart/form-data',
      },
      timeout: 60000,
    });
    return response.data;
  },

  // Spaced repetition stats and chunk card generation
  async getFlashcardStats() {
    const response = await apiClient.get('/flashcards/stats');
    return response.data;
  },

  async generateFlashcardsFromPdf(bookId, count = 5) {
    const response = await apiClient.post('/flashcards/generate-from-pdf', {
      book_id: bookId,
      count,
    });
    return response.data;
  },
};

export default aiService;
