import { useEffect, useRef, useState } from "react";
import axios from "axios";
import {
  Activity, Bot, Brain, Check, ChevronDown, FileText, Menu, MessageSquare,
  Paperclip, Plus, Send, Settings2, ShieldCheck, Sparkles, Trash2, User, X
} from "lucide-react";

const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL || "http://127.0.0.1:8000" });
type Conversation = { id: string; title: string; updated_at: string };
type Message = { id: string; role: string; content: string; metadata?: Record<string, unknown> | null };
type Memory = { id: string; key: string; category: string; content: string; importance: number; confidence: number; status: string; source_conversation_id?: string | null };
type RetrievedMemory = { memory_id: string; key: string; category: string; content: string; relevance_score: number; source_conversation_title?: string | null; source_messages?: { message_id: string; content: string }[] };
type RetrievedDocument = { document_id: string; filename: string; page?: number | null; chunk_index: number; content: string; relevance_score: number };
type DocumentItem = { id: string; filename: string; file_type: string; chunk_count: number; status: string; created_at: string };
type ToolRun = { id: string; tool_name: string; status: string; duration_ms: number; error_message?: string | null; created_at: string };
type ChatResult = { conversation_id: string; reply: string; retrieved_memories: RetrievedMemory[]; retrieved_documents: RetrievedDocument[]; memory_retrieval_error?: string | null; document_retrieval_error?: string | null };

type Section = "chat" | "memory" | "documents" | "activity";

export default function App() {
  const [section, setSection] = useState<Section>("chat");
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [messages, setMessages] = useState<Message[]>([]);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [memories, setMemories] = useState<Memory[]>([]);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [tools, setTools] = useState<ToolRun[]>([]);
  const [trace, setTrace] = useState<ChatResult | null>(null);
  const [error, setError] = useState("");
  const [mobileOpen, setMobileOpen] = useState(false);
  const [uploading, setUploading] = useState(false);
  const bottomRef = useRef<HTMLDivElement>(null);

  const loadConversations = async () => { const r = await api.get<Conversation[]>("/api/v1/conversations"); setConversations(r.data); };
  const loadMemories = async () => { const r = await api.get<Memory[]>("/api/v1/memories"); setMemories(r.data); };
  const loadDocuments = async () => { const r = await api.get<DocumentItem[]>("/api/v1/documents"); setDocuments(r.data); };
  const loadTools = async () => { const r = await api.get<ToolRun[]>("/api/v1/tools/executions"); setTools(r.data); };

  useEffect(() => { void loadConversations().catch(() => setError("Cannot connect to JARVIS API. Start the FastAPI backend and check its URL.")); }, []);
  useEffect(() => { if (section === "memory") void loadMemories().catch(() => setError("Could not load memories.")); if (section === "documents") void loadDocuments().catch(() => setError("Could not load documents.")); if (section === "activity") void loadTools().catch(() => setError("Could not load tool activity.")); }, [section]);
  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages, busy]);

  const openConversation = async (id: string) => {
    setBusy(true); setError(""); setConversationId(id); setTrace(null); setSection("chat"); setMobileOpen(false);
    try { const r = await api.get<{ messages: Message[] }>(`/api/v1/conversations/${id}`); setMessages(r.data.messages.filter(m => m.role === "user" || m.role === "assistant")); }
    catch { setError("Could not open this conversation."); } finally { setBusy(false); }
  };

  const newChat = () => { setConversationId(null); setMessages([]); setTrace(null); setDraft(""); setSection("chat"); setMobileOpen(false); setError(""); };

  const sendMessage = async () => {
    const message = draft.trim(); if (!message || busy) return;
    setDraft(""); setError(""); setBusy(true);
    const optimistic: Message = { id: `temp-${Date.now()}`, role: "user", content: message };
    setMessages(old => [...old, optimistic]);
    try {
      const r = await api.post<ChatResult>("/api/v1/chat", { conversation_id: conversationId, message });
      setConversationId(r.data.conversation_id); setTrace(r.data);
      setMessages(old => [...old.filter(m => !m.id.startsWith("temp-")), { id: `assistant-${Date.now()}`, role: "assistant", content: r.data.reply }]);
      await loadConversations();
    } catch (e) {
      const detail = axios.isAxiosError(e) ? (e.response?.data?.detail || e.message) : "Unexpected error";
      setError(String(detail)); setMessages(old => old.filter(m => !m.id.startsWith("temp-")));
      setDraft(message);
    } finally { setBusy(false); }
  };

  const upload = async (file?: File) => {
    if (!file) return; setUploading(true); setError("");
    const form = new FormData(); form.append("file", file);
    try { await api.post("/api/v1/documents", form); await loadDocuments(); }
    catch (e) { setError(axios.isAxiosError(e) ? String(e.response?.data?.detail || e.message) : "Upload failed."); }
    finally { setUploading(false); }
  };

  const deleteDocument = async (id: string) => {
    if (!window.confirm("Delete this document and its indexed chunks?")) return;
    try { await api.delete(`/api/v1/documents/${id}`); await loadDocuments(); }
    catch { setError("Document deletion failed."); }
  };

  const deleteMemory = async (id: string) => {
    if (!window.confirm("Delete this memory?")) return;
    try { await api.delete(`/api/v1/memories/${id}`); await loadMemories(); }
    catch { setError("Memory deletion failed."); }
  };

  const nav = [
    { id: "chat" as const, label: "Conversations", icon: MessageSquare },
    { id: "memory" as const, label: "Memory", icon: Brain },
    { id: "documents" as const, label: "Knowledge base", icon: FileText },
    { id: "activity" as const, label: "Tool activity", icon: Activity },
  ];

  return <div className="app-shell">
    {mobileOpen && <button className="mobile-scrim" aria-label="Close menu" onClick={() => setMobileOpen(false)} />}
    <aside className={`sidebar ${mobileOpen ? "sidebar-open" : ""}`}>
      <div className="brand"><div className="brand-mark"><Sparkles size={19} /></div><div><strong>JARVIS</strong><span>PERSONAL INTELLIGENCE</span></div><button className="icon-btn close-menu" onClick={() => setMobileOpen(false)}><X size={18}/></button></div>
      <button className="new-chat" onClick={newChat}><Plus size={17}/> New conversation</button>
      <div className="nav-label">WORKSPACE</div>
      <nav className="main-nav">{nav.map(item => { const Icon = item.icon; return <button key={item.id} className={section === item.id ? "nav-item active" : "nav-item"} onClick={() => { setSection(item.id); setMobileOpen(false); }}><Icon size={17}/>{item.label}</button>; })}</nav>
      <div className="nav-label recent-label">RECENT CHATS</div>
      <div className="conversation-list">{conversations.map(c => <button key={c.id} className={conversationId === c.id && section === "chat" ? "conversation active" : "conversation"} onClick={() => void openConversation(c.id)}><MessageSquare size={14}/><span>{c.title || "Untitled conversation"}</span></button>)}</div>
      <div className="sidebar-bottom"><div className="status-dot"/><span>Backend connection</span><span className="online">LOCAL</span></div>
    </aside>

    <main className="main-area">
      <header className="topbar"><button className="icon-btn mobile-menu" onClick={() => setMobileOpen(true)}><Menu size={20}/></button><div className="breadcrumb">WORKSPACE <span>/</span> <b>{nav.find(n => n.id === section)?.label.toUpperCase()}</b></div><div className="topbar-right"><span className="secure"><ShieldCheck size={15}/> Private workspace</span><div className="avatar"><User size={16}/></div></div></header>
      {error && <div className="error-banner"><span>{error}</span><button onClick={() => setError("")}><X size={15}/></button></div>}

      {section === "chat" && <div className="chat-layout">
        <section className="chat-main">
          {messages.length === 0 ? <div className="welcome"><div className="orb"><Bot size={34}/></div><div className="eyebrow"><span/> YOUR PERSONAL AI ASSISTANT</div><h1>Good to see you.<br/><em>What’s on your mind?</em></h1><p>Ask anything. JARVIS can use your saved memories, conversations and documents to give you context-aware answers.</p><div className="suggestions"><button onClick={() => setDraft("What do you remember about my current projects?")}> <Brain size={16}/> Explore my memories</button><button onClick={() => setDraft("Summarize the documents in my knowledge base.")}><FileText size={16}/> Search my documents</button><button onClick={() => setDraft("What tools can you use?")}><Activity size={16}/> Explore capabilities</button></div></div>
            : <div className="messages">{messages.map(m => <div className={`message-row ${m.role}`} key={m.id}><div className="message-avatar">{m.role === "user" ? <User size={16}/> : <Sparkles size={16}/>}</div><div className="message-body"><div className="message-author">{m.role === "user" ? "YOU" : "JARVIS"}</div><div className="message-text">{m.content}</div></div></div>)}{busy && <div className="message-row assistant"><div className="message-avatar"><Sparkles size={16}/></div><div className="message-body"><div className="message-author">JARVIS</div><div className="typing"><i/><i/><i/></div></div></div>}<div ref={bottomRef}/></div>}
          <div className="composer-wrap"><div className="composer"><textarea value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={e => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); void sendMessage(); } }} placeholder="Message JARVIS..." rows={1}/><div className="composer-actions"><span><span className="pulse-dot"/> Memory-aware assistant</span><button className="send-btn" disabled={!draft.trim() || busy} onClick={() => void sendMessage()}><Send size={17}/></button></div></div><div className="composer-hint">JARVIS can make mistakes. Verify important information.</div></div>
        </section>
        <aside className="inspector"><div className="inspector-heading"><div><span className="eyebrow">LIVE CONTEXT</span><h3>Retrieval inspector</h3></div><Settings2 size={17}/></div>
          {!trace ? <div className="inspector-empty"><div className="empty-icon"><Brain size={20}/></div><strong>Nothing retrieved yet</strong><p>After you send a message, see exactly which memories and document passages informed the response.</p></div> : <>
            <div className="trace-summary"><div><span>MEMORIES</span><b>{trace.retrieved_memories?.length || 0}</b></div><div><span>DOCUMENT CHUNKS</span><b>{trace.retrieved_documents?.length || 0}</b></div></div>
            <div className="trace-section"><div className="trace-title"><Brain size={15}/> Retrieved memories</div>{trace.retrieved_memories?.length ? trace.retrieved_memories.map(m => <div className="trace-card" key={m.memory_id}><div className="trace-card-top"><b>{m.key}</b><span>{Math.round(m.relevance_score * 100)}% match</span></div><p>{m.content}</p><small>{m.category} · {m.source_conversation_title || "Conversation source"}</small>{m.source_messages?.map(s => <blockquote key={s.message_id}>Source: {s.content}</blockquote>)}</div>) : <div className="trace-none">No memories passed the relevance threshold.</div>}</div>
            <div className="trace-section"><div className="trace-title"><FileText size={15}/> Retrieved document chunks</div>{trace.retrieved_documents?.length ? trace.retrieved_documents.map((d, i) => <div className="trace-card" key={`${d.document_id}-${d.chunk_index}-${i}`}><div className="trace-card-top"><b>{d.filename}</b><span>{Math.round(d.relevance_score * 100)}%</span></div><small>Chunk {d.chunk_index + 1}{d.page ? ` · Page ${d.page}` : ""}</small><p>{d.content}</p></div>) : <div className="trace-none">No document passages retrieved.</div>}</div>
            {(trace.memory_retrieval_error || trace.document_retrieval_error) && <div className="warning">Some retrieval sources were unavailable for this response.</div>}
          </>}
        </aside>
      </div>}

      {section === "memory" && <div className="page-content"><div className="page-heading"><div><div className="eyebrow">PERSONAL CONTEXT</div><h1>Memory vault</h1><p>Inspect, understand and manage what JARVIS remembers.</p></div><button className="outline-btn" onClick={() => void loadMemories()}>Refresh</button></div><div className="stat-row"><div className="stat-card"><span>ACTIVE MEMORIES</span><b>{memories.length}</b></div><div className="stat-card"><span>CATEGORIES</span><b>{new Set(memories.map(m => m.category)).size}</b></div><div className="stat-card"><span>STATUS</span><b className="green-text">Synced</b></div></div><div className="memory-grid">{memories.map(m => <article className="data-card" key={m.id}><div className="data-card-top"><span className="tag">{m.category}</span><button className="icon-btn danger" title="Delete memory" onClick={() => void deleteMemory(m.id)}><Trash2 size={16}/></button></div><h3>{m.key.replaceAll("_", " ")}</h3><p>{m.content}</p><div className="card-meta"><span>Importance {m.importance}/5</span><span>Confidence {Math.round(m.confidence * 100)}%</span></div></article>)}</div>{memories.length === 0 && <div className="empty-panel">No saved memories found yet. Continue chatting with JARVIS to build memory.</div>}</div>}

      {section === "documents" && <div className="page-content"><div className="page-heading"><div><div className="eyebrow">PERSONAL KNOWLEDGE</div><h1>Document library</h1><p>Upload files and let JARVIS retrieve relevant passages during conversations.</p></div><label className="primary-btn upload-btn"><Paperclip size={16}/>{uploading ? "Uploading..." : "Upload document"}<input type="file" accept=".pdf,.docx,.txt,.md" disabled={uploading} onChange={e => { void upload(e.target.files?.[0]); e.currentTarget.value = ""; }}/></label></div><div className="document-note"><ShieldCheck size={18}/><span>Supported formats: PDF, DOCX, TXT and Markdown. Files are stored by your local backend.</span></div><div className="document-list">{documents.map(d => <article className="document-item" key={d.id}><div className="file-icon"><FileText size={21}/></div><div className="document-info"><b>{d.filename}</b><span>{d.file_type.toUpperCase()} · {d.chunk_count} indexed chunks · {d.status}</span></div><button className="icon-btn danger" title="Delete document" onClick={() => void deleteDocument(d.id)}><Trash2 size={16}/></button></article>)}</div>{documents.length === 0 && <div className="empty-panel">Your knowledge base is empty. Upload a document to get started.</div>}</div>}

      {section === "activity" && <div className="page-content"><div className="page-heading"><div><div className="eyebrow">OBSERVABILITY</div><h1>Tool activity</h1><p>Review tool calls made by JARVIS and their execution status.</p></div><button className="outline-btn" onClick={() => void loadTools()}>Refresh</button></div><div className="activity-list">{tools.map(t => <article className="activity-item" key={t.id}><div className={t.status === "success" ? "activity-icon success" : "activity-icon failed"}>{t.status === "success" ? <Check size={17}/> : <Activity size={17}/>}</div><div className="activity-info"><b>{t.tool_name}</b><span>{new Date(t.created_at).toLocaleString()} · {Math.round(t.duration_ms)} ms</span>{t.error_message && <small>{t.error_message}</small>}</div><span className={t.status === "success" ? "status-pill success-pill" : "status-pill failed-pill"}>{t.status}</span></article>)}</div>{tools.length === 0 && <div className="empty-panel">No tool executions recorded yet.</div>}</div>}
    </main>
  </div>;
}
