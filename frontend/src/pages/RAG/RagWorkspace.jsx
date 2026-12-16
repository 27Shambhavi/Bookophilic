import React, { useState, useEffect } from 'react';
import Navbar from '../../components/Navbar/Navbar';
import Sidebar from '../../components/Sidebar/Sidebar';
import {
  Loader2,
  Sparkles,
  BookOpen,
  FileText,
  Brain,
  ArrowRight,
  Globe,
  Link2,
  Trash2,
  ChevronDown,
  ChevronUp,
  AlertTriangle,
  ExternalLink,
  Search,
  Cpu,
} from 'lucide-react';
import aiService from '../../services/aiService';
import authService from '../../services/authService';
import mentorService from '../../services/mentor_service';
import { useNavigate } from 'react-router-dom';

const ROUTE_META = {
  library_rag: { label: 'Library', badge: 'bg-teal-500/15 text-teal-300 border-teal-500/30' },
  web_rag: { label: 'Web page', badge: 'bg-cyan-500/15 text-cyan-300 border-cyan-500/30' },
  web_search: { label: 'Web search', badge: 'bg-amber-500/15 text-amber-300 border-amber-500/30' },
  flashcards: { label: 'Flashcards', badge: 'bg-pink-500/15 text-pink-300 border-pink-500/30' },
  study_review: { label: 'Study', badge: 'bg-violet-500/15 text-violet-300 border-violet-500/30' },
  recommend_books: { label: 'Recommendations', badge: 'bg-indigo-500/15 text-indigo-300 border-indigo-500/30' },
  mentor: { label: 'Mentor', badge: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30' },
  general: { label: 'General', badge: 'bg-slate-500/15 text-slate-300 border-slate-500/30' },
};

export default function RagWorkspace() {
  const navigate = useNavigate();
  const [mode, setMode] = useState('agentic'); // 'agentic' | 'classic'
  const [agenticUnavailableNotice, setAgenticUnavailableNotice] = useState('');
  const [query, setQuery] = useState('');
  const [loading, setLoading] = useState(false);
  const [activeMentor, setActiveMentor] = useState(mentorService.getMentor());
  const [expandedTraces, setExpandedTraces] = useState({});

  // Web RAG URL ingestion state
  const [urlInput, setUrlInput] = useState('');
  const [ingestingUrl, setIngestingUrl] = useState(false);
  const [urlError, setUrlError] = useState('');
  const [urlSuccess, setUrlSuccess] = useState('');
  const [webSources, setWebSources] = useState([]);

  const [chats, setChats] = useState([
    {
      role: 'assistant',
      content:
        "Hello! Welcome to your Ask My Library Workspace. In Agentic mode, I automatically route between your personal books & notes, ingested web pages, web search fallback, flashcards, SM-2 study reviews, book recommendations, and your active philosophical mentor.",
      sources: [],
      trace: [],
      route: null,
      usedFallback: false,
      providerUsed: null,
    },
  ]);

  useEffect(() => {
    if (!authService.getToken()) {
      navigate('/login');
      return;
    }

    const loadWebSources = async () => {
      try {
        const health = await aiService.getHealth().catch(() => null);
        if (health && health.agentic === false) {
          setAgenticUnavailableNotice(
            'Agentic RAG is unavailable on this server — falling back to Classic Library RAG.'
          );
          setMode('classic');
          return;
        }
        const list = await aiService.getWebSources();
        setWebSources(Array.isArray(list) ? list : []);
      } catch (err) {
        if (err?.response?.status === 503) {
          setAgenticUnavailableNotice(
            'Agentic RAG is unavailable on this server — falling back to Classic Library RAG.'
          );
          setMode('classic');
        } else {
          console.error('Failed to load web sources', err);
        }
      }
    };
    loadWebSources();

    const handleMentorChange = () => {
      setActiveMentor(mentorService.getMentor());
    };
    window.addEventListener('mentor_changed', handleMentorChange);
    return () => window.removeEventListener('mentor_changed', handleMentorChange);
  }, [navigate]);

  const toggleTrace = (idx) => {
    setExpandedTraces((prev) => ({ ...prev, [idx]: !prev[idx] }));
  };

  const handleIngestUrl = async (e) => {
    e.preventDefault();
    if (!urlInput.trim()) return;

    setIngestingUrl(true);
    setUrlError('');
    setUrlSuccess('');
    try {
      const res = await aiService.ingestWebUrl(urlInput.trim());
      setUrlSuccess(
        res.already_indexed
          ? `Re-activated "${res.title}" (${res.chunks_indexed} chunks).`
          : `Indexed "${res.title}" (${res.chunks_indexed} chunks).`
      );
      setUrlInput('');
      const updated = await aiService.getWebSources();
      setWebSources(Array.isArray(updated) ? updated : []);
    } catch (err) {
      const msg =
        err.response?.data?.detail ||
        'Could not index that URL. Please use a valid public http/https reading page.';
      setUrlError(msg);
    } finally {
      setIngestingUrl(false);
    }
  };

  const handleDeleteWebSource = async (docId) => {
    try {
      await aiService.deleteWebSource(docId);
      setWebSources((prev) => prev.filter((s) => s.doc_id !== docId));
    } catch (err) {
      console.error('Failed to delete web source', err);
      setUrlError(err.response?.data?.detail || 'Failed to remove web source.');
    }
  };

  const handleQuerySubmit = async (e) => {
    e.preventDefault();
    if (!query.trim()) return;

    const userMsg = query.trim();
    const historySnapshot = chats
      .filter((c) => c.role === 'user' || c.role === 'assistant')
      .slice(-8)
      .map((c) => ({ role: c.role, content: c.content }));

    setChats((prev) => [...prev, { role: 'user', content: userMsg }]);
    setQuery('');
    setLoading(true);

    try {
      if (mode === 'classic') {
        const res = await aiService.queryRag(userMsg);
        setChats((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: res.answer,
            sources: res.sources || [],
            trace: [],
            route: 'library_rag',
            usedFallback: false,
            providerUsed: 'classic',
          },
        ]);
      } else {
        try {
          const res = await aiService.queryAgenticRag(userMsg, {
            chatHistory: historySnapshot,
            mentor: activeMentor,
          });
          setChats((prev) => [
            ...prev,
            {
              role: 'assistant',
              content: res.answer,
              sources: res.sources || [],
              trace: res.trace || [],
              route: res.route || 'library_rag',
              usedFallback: Boolean(res.used_fallback),
              providerUsed: res.provider_used || 'none',
            },
          ]);
        } catch (agentErr) {
          if (agentErr?.response?.status === 503) {
            setAgenticUnavailableNotice(
              agentErr.response?.data?.detail ||
                'Agentic RAG is currently unavailable — answered using Classic Library RAG.'
            );
            setMode('classic');
            const classicRes = await aiService.queryRag(userMsg);
            setChats((prev) => [
              ...prev,
              {
                role: 'assistant',
                content: classicRes.answer,
                sources: classicRes.sources || [],
                trace: [],
                route: 'library_rag',
                usedFallback: false,
                providerUsed: 'classic-fallback',
              },
            ]);
          } else {
            throw agentErr;
          }
        }
      }
    } catch (err) {
      console.error(err);
      const errMsg =
        err.response?.data?.detail ||
        'I encountered an error querying your RAG workspace. Please verify the backend is running.';
      setChats((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: errMsg,
          sources: [],
          trace: [],
          route: null,
          usedFallback: false,
          providerUsed: null,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const getSourceIcon = (src) => {
    const type = (src.source_type || src.type || '').toLowerCase();
    if (type.includes('web')) return <Globe className="w-3.5 h-3.5 text-cyan-400" />;
    if (type.includes('book') || type.includes('pdf')) return <BookOpen className="w-3.5 h-3.5 text-teal-400" />;
    if (type.includes('note')) return <FileText className="w-3.5 h-3.5 text-amber-400" />;
    return <Brain className="w-3.5 h-3.5 text-pink-400" />;
  };

  const formatSourceLabel = (src) => {
    const title = src.title || 'Source';
    if (src.page_number) {
      return `${title} • p.${src.page_number}`;
    }
    if (typeof src.chunk_index === 'number' && !src.url) {
      return `${title} • chunk ${src.chunk_index + 1}`;
    }
    return title;
  };

  return (
    <div className="min-h-screen bg-slate-950 bg-mesh flex flex-col">
      <Navbar />
      <div className="flex flex-1">
        <Sidebar />
        <main className="flex-1 p-6 md:p-8 space-y-6 max-w-7xl mx-auto w-full grid grid-cols-1 lg:grid-cols-3 gap-8">
          {/* Chat Workspace */}
          <div className="lg:col-span-2 flex flex-col h-[calc(100vh-140px)] justify-between space-y-4">
            {/* Header & Classic / Agentic Toggle */}
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
              <div>
                <h1 className="text-3xl font-extrabold text-white tracking-tight flex items-center gap-2.5">
                  <Sparkles className="w-8 h-8 text-primary-500 animate-pulse-glow" /> Ask My Library
                </h1>
                <p className="text-slate-400 text-sm mt-1">
                  {mode === 'agentic'
                    ? `Agentic Supervisor active • Mentor: ${activeMentor}`
                    : 'Classic semantic RAG over your personal books, notes & flashcards'}
                </p>
              </div>

              <div className="inline-flex rounded-xl bg-slate-900 border border-white/10 p-1 self-start sm:self-auto">
                <button
                  type="button"
                  onClick={() => setMode('classic')}
                  className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer ${
                    mode === 'classic'
                      ? 'bg-white/10 text-white border border-white/10'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  Classic
                </button>
                <button
                  type="button"
                  onClick={() => setMode('agentic')}
                  className={`px-3.5 py-1.5 rounded-lg text-xs font-bold transition-all cursor-pointer flex items-center gap-1.5 ${
                    mode === 'agentic'
                      ? 'bg-primary-500 text-white shadow-glass-glow'
                      : 'text-slate-400 hover:text-slate-200'
                  }`}
                >
                  <Cpu className="w-3.5 h-3.5" /> Agentic
                </button>
              </div>
            </div>

            {/* Chats Container */}
            {agenticUnavailableNotice && (
              <div className="flex items-start gap-2 rounded-2xl bg-amber-500/10 border border-amber-500/25 px-4 py-2.5 text-xs text-amber-300">
                <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                <span>{agenticUnavailableNotice}</span>
              </div>
            )}
            <div className="flex-1 overflow-y-auto p-4 bg-slate-900/40 border border-white/5 rounded-3xl space-y-4 pr-2 scrollbar-thin scrollbar-thumb-white/5">
              {chats.map((chat, i) => {
                const routeInfo = chat.route ? ROUTE_META[chat.route] || ROUTE_META.general : null;
                const retryCount = (chat.trace || []).filter((t) => t.node === 'rewrite_query').length;
                const isTraceExpanded = Boolean(expandedTraces[i]);

                return (
                  <div
                    key={i}
                    className={`flex flex-col ${chat.role === 'user' ? 'items-end' : 'items-start'} space-y-2 animate-fadeIn`}
                  >
                    <div
                      className={`max-w-[88%] rounded-2xl px-5 py-3 text-sm leading-relaxed ${
                        chat.role === 'user'
                          ? 'bg-primary-500/20 text-slate-100 border border-primary-500/30'
                          : 'bg-white/5 text-slate-200 border border-white/5'
                      }`}
                    >
                      <div className="flex items-center justify-between gap-3 mb-1.5">
                        <span className="text-[10px] font-bold text-slate-500 uppercase tracking-widest">
                          {chat.role === 'user' ? 'Your Query' : mode === 'agentic' ? 'Agentic Assistant' : 'RAG Assistant'}
                        </span>

                        {chat.role === 'assistant' && routeInfo && (
                          <span className={`px-2 py-0.5 rounded-md text-[10px] font-bold border ${routeInfo.badge}`}>
                            {routeInfo.label}
                          </span>
                        )}
                      </div>

                      {chat.role === 'assistant' && chat.usedFallback && (
                        <div className="mb-2.5 flex items-start gap-2 rounded-xl bg-amber-500/10 border border-amber-500/25 px-3 py-2 text-xs text-amber-300">
                          <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5 text-amber-400" />
                          <span>
                            Not found in your personal library — web search fallback was used to answer this query.
                          </span>
                        </div>
                      )}

                      <p className="whitespace-pre-line">{chat.content}</p>
                    </div>

                    {/* Sources display */}
                    {chat.role === 'assistant' && chat.sources && chat.sources.length > 0 && (
                      <div className="pl-2 space-y-1.5 max-w-[88%] animate-fadeIn">
                        <span className="text-[10px] font-bold text-teal-400 uppercase tracking-wider block">
                          Sources:
                        </span>
                        <div className="flex flex-wrap gap-2">
                          {chat.sources.map((src, sIdx) =>
                            src.url ? (
                              <a
                                key={sIdx}
                                href={src.url}
                                target="_blank"
                                rel="noopener noreferrer"
                                className="flex items-center gap-1.5 bg-slate-950/60 hover:bg-slate-900 border border-cyan-500/20 px-2.5 py-1 rounded-lg text-[10px] font-semibold text-cyan-300 transition-all"
                                title={src.snippet || src.content || src.url}
                              >
                                {getSourceIcon(src)}
                                <span className="max-w-[200px] truncate">{src.title || src.url}</span>
                                <ExternalLink className="w-3 h-3 opacity-80" />
                              </a>
                            ) : (
                              <div
                                key={sIdx}
                                className="flex items-center gap-1.5 bg-slate-950/60 border border-white/5 px-2.5 py-1 rounded-lg text-[10px] font-semibold text-slate-300"
                                title={src.snippet || src.content || ''}
                              >
                                {getSourceIcon(src)}
                                <span>{formatSourceLabel(src)}</span>
                                {typeof src.score === 'number' && (
                                  <span className="text-teal-400/80 font-bold bg-teal-500/10 px-1 rounded">
                                    {src.score}
                                  </span>
                                )}
                              </div>
                            )
                          )}
                        </div>
                      </div>
                    )}

                    {/* Collapsible "How I answered" trace panel */}
                    {chat.role === 'assistant' && chat.trace && chat.trace.length > 0 && (
                      <div className="pl-2 max-w-[88%] w-full">
                        <button
                          type="button"
                          onClick={() => toggleTrace(i)}
                          className="flex items-center gap-1.5 text-[11px] font-bold text-slate-400 hover:text-slate-200 transition-colors cursor-pointer"
                        >
                          {isTraceExpanded ? (
                            <ChevronUp className="w-3.5 h-3.5" />
                          ) : (
                            <ChevronDown className="w-3.5 h-3.5" />
                          )}
                          <span>
                            How I answered ({chat.trace.length} steps
                            {retryCount > 0 ? `, ${retryCount} ${retryCount === 1 ? 'retry' : 'retries'}` : ''})
                          </span>
                        </button>

                        {isTraceExpanded && (
                          <div className="mt-2 rounded-2xl bg-slate-950/70 border border-white/10 p-3 space-y-2 text-[11px] text-slate-300">
                            <div className="flex flex-wrap gap-2 text-[10px] text-slate-400 pb-1.5 border-b border-white/5">
                              <span>
                                Route: <strong className="text-white">{chat.route}</strong>
                              </span>
                              <span>•</span>
                              <span>
                                Retries: <strong className="text-white">{retryCount}</strong>
                              </span>
                              {chat.providerUsed && (
                                <>
                                  <span>•</span>
                                  <span>
                                    Provider: <strong className="text-teal-400">{chat.providerUsed}</strong>
                                  </span>
                                </>
                              )}
                            </div>
                            <ol className="space-y-1.5">
                              {chat.trace.map((step, tIdx) => (
                                <li key={tIdx} className="flex items-start justify-between gap-2">
                                  <div>
                                    <span className="font-mono text-[10px] text-primary-400 font-bold">
                                      {step.node}
                                    </span>
                                    <span className="text-slate-300 ml-2">{step.action}</span>
                                  </div>
                                  <span className="text-[10px] text-slate-500 shrink-0">
                                    {step.duration_ms} ms
                                  </span>
                                </li>
                              ))}
                            </ol>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}

              {loading && (
                <div className="flex items-center gap-2 text-xs text-slate-500 pl-1 font-semibold animate-pulse">
                  <Loader2 className="w-4 h-4 animate-spin text-primary-500" />
                  {mode === 'agentic'
                    ? 'Supervisor routing & verifying grounded context...'
                    : 'Embedding query & retrieving cognitive vectors...'}
                </div>
              )}
            </div>

            {/* Clickable Suggestion Chips */}
            <div className="space-y-2 pt-1">
              <span className="text-[10px] font-bold text-indigo-400 uppercase tracking-widest block select-none">
                Tap a prompt to test your workspace:
              </span>
              <div className="flex flex-wrap gap-2">
                {[
                  'What are my key learnings on resilience?',
                  'Compare stoicism and habit loops across my books.',
                  'What flashcards are due for review today?',
                  'Recommend my next book based on my library.',
                ].map((promptText) => (
                  <button
                    key={promptText}
                    type="button"
                    onClick={() => setQuery(promptText)}
                    className="px-3 py-1.5 rounded-xl bg-white/5 hover:bg-indigo-500/10 border border-white/5 hover:border-indigo-500/20 text-[10px] font-semibold text-slate-300 hover:text-white transition-all cursor-pointer select-none"
                  >
                    {promptText}
                  </button>
                ))}
              </div>
            </div>

            {/* Input Bar */}
            <form onSubmit={handleQuerySubmit} className="flex gap-3 relative">
              <input
                type="text"
                disabled={loading}
                placeholder={
                  mode === 'agentic'
                    ? 'Ask about your books, ingested URLs, due cards, recommendations, or mentor...'
                    : "Ask e.g. 'What books taught resilience?' or 'Show me stoicism concepts'..."
                }
                className="flex-1 bg-slate-900 border border-white/5 focus:border-primary-500 rounded-2xl pl-5 pr-14 py-4 text-sm text-slate-100 placeholder-slate-500 focus:outline-none transition-all shadow-inner"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
              />
              <button
                type="submit"
                disabled={loading || !query.trim()}
                className="absolute right-2 top-2 p-2 rounded-xl bg-primary-500 hover:bg-primary-600 disabled:opacity-50 text-white shadow-glass-glow transition-all active:scale-95 flex items-center justify-center cursor-pointer"
              >
                <ArrowRight className="w-5 h-5" />
              </button>
            </form>
          </div>

          {/* Right Column: Web URL Ingestion + Agentic Capabilities */}
          <div className="space-y-6 lg:h-[calc(100vh-140px)] overflow-y-auto pr-2 font-sans">
            {/* Add URL to library (Web RAG) */}
            <div className="glass-panel rounded-2xl p-5 border border-white/10 space-y-4">
              <div className="flex items-center gap-2">
                <Globe className="w-5 h-5 text-cyan-400" />
                <h3 className="text-sm font-extrabold text-white uppercase tracking-wider">
                  Add URL to Library
                </h3>
              </div>
              <p className="text-xs text-slate-400 leading-relaxed">
                Index a public article, Wikipedia book summary, or essay so Agentic RAG can answer follow-up questions grounded in that page.
              </p>

              <form onSubmit={handleIngestUrl} className="space-y-2.5">
                <div className="relative">
                  <Link2 className="w-4 h-4 text-slate-500 absolute left-3 top-3" />
                  <input
                    type="url"
                    disabled={ingestingUrl}
                    placeholder="https://en.wikipedia.org/wiki/Meditations"
                    value={urlInput}
                    onChange={(e) => setUrlInput(e.target.value)}
                    className="w-full bg-slate-900 border border-white/10 focus:border-cyan-500 rounded-xl pl-9 pr-3 py-2.5 text-xs text-slate-100 placeholder-slate-500 focus:outline-none"
                  />
                </div>
                <button
                  type="submit"
                  disabled={ingestingUrl || !urlInput.trim()}
                  className="w-full py-2.5 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 border border-cyan-500/30 text-cyan-300 font-bold text-xs flex items-center justify-center gap-2 transition-all disabled:opacity-50 cursor-pointer"
                >
                  {ingestingUrl ? (
                    <>
                      <Loader2 className="w-3.5 h-3.5 animate-spin" /> Indexing page...
                    </>
                  ) : (
                    <>
                      <Search className="w-3.5 h-3.5" /> Index Web Page
                    </>
                  )}
                </button>
              </form>

              {urlError && (
                <div className="text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-xl p-2.5">
                  {urlError}
                </div>
              )}
              {urlSuccess && (
                <div className="text-xs text-teal-300 bg-teal-500/10 border border-teal-500/20 rounded-xl p-2.5">
                  {urlSuccess}
                </div>
              )}

              {webSources.length > 0 && (
                <div className="space-y-2 pt-2 border-t border-white/5">
                  <span className="text-[10px] font-bold text-slate-400 uppercase tracking-wider block">
                    Indexed Web Sources ({webSources.length})
                  </span>
                  <div className="space-y-2 max-h-48 overflow-y-auto pr-1">
                    {webSources.map((src) => (
                      <div
                        key={src.doc_id}
                        className="flex items-center justify-between gap-2 bg-slate-950/60 border border-white/5 rounded-xl px-3 py-2 text-xs"
                      >
                        <div className="min-w-0 flex-1">
                          <a
                            href={src.url}
                            target="_blank"
                            rel="noopener noreferrer"
                            className="font-semibold text-slate-200 hover:text-cyan-300 truncate block"
                            title={src.url}
                          >
                            {src.title}
                          </a>
                          <span className="text-[10px] text-slate-500">
                            {src.chunks_count} chunks {src.is_active ? '• Active' : ''}
                          </span>
                        </div>
                        <button
                          type="button"
                          onClick={() => handleDeleteWebSource(src.doc_id)}
                          className="p-1.5 rounded-lg text-slate-400 hover:text-red-400 hover:bg-red-500/10 transition-colors cursor-pointer"
                          title="Remove web source"
                        >
                          <Trash2 className="w-3.5 h-3.5" />
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              )}
            </div>

            {/* Capabilities Overview */}
            <div className="space-y-3 select-none">
              <h3 className="text-sm font-extrabold text-white uppercase tracking-wider flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-teal-400" /> Agentic Capabilities
              </h3>

              <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-1">
                <span className="text-xs font-bold text-teal-400 block">1. Self-Correcting Library RAG</span>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Grades retrieved book/PDF/note chunks, rewrites weak queries, and falls back to web search with an explicit notice if absent from your shelves.
                </p>
              </div>

              <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-1">
                <span className="text-xs font-bold text-cyan-400 block">2. Web Page RAG & Verification</span>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Add public articles for follow-up Q&A. Answers verify claims against retrieved context and cite book pages or URLs.
                </p>
              </div>

              <div className="glass-panel rounded-2xl p-4 border border-white/5 space-y-1">
                <span className="text-xs font-bold text-pink-400 block">3. Study & Mentor Actions</span>
                <p className="text-[11px] text-slate-400 leading-relaxed">
                  Ask to generate SM-2 flashcards, check due/weak cards, get book matches, or consult {activeMentor}.
                </p>
              </div>
            </div>
          </div>
        </main>
      </div>
    </div>
  );
}
