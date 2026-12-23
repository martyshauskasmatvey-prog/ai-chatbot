import { useCallback, useEffect, useRef, useState } from 'react'

const LANGUAGES = [
  { value: 'ru', label: 'Русский' },
  { value: 'en', label: 'English' },
  { value: 'de', label: 'Deutsch' },
  { value: 'es', label: 'Español' },
  { value: 'zh', label: '中文' },
]

function formatTime(iso) {
  if (!iso) return ''
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })
}

function renderInline(text) {
  return text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    if (part.startsWith('**') && part.endsWith('**')) {
      return <strong key={i}>{part.slice(2, -2)}</strong>
    }
    if (part.startsWith('`') && part.endsWith('`')) {
      return <code key={i}>{part.slice(1, -1)}</code>
    }
    return <span key={i}>{part}</span>
  })
}

async function parseSSE(response, onEvent) {
  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    let sep = buffer.indexOf('\n\n')
    while (sep !== -1) {
      const block = buffer.slice(0, sep)
      buffer = buffer.slice(sep + 2)
      const lines = block.split('\n')
      const event = lines.find((l) => l.startsWith('event:'))?.slice(6).trim() || 'message'
      const data = lines.filter((l) => l.startsWith('data:')).map((l) => l.slice(5).trim()).join('\n')
      if (data) {
        try { onEvent(event, JSON.parse(data)) } catch { /* ignore malformed chunk */ }
      }
      sep = buffer.indexOf('\n\n')
    }
  }
}

export default function App() {
  const [messages, setMessages] = useState([])
  const [conversations, setConversations] = useState([])
  const [conversationId, setConversationId] = useState(null)
  const [input, setInput] = useState('')
  const [language, setLanguage] = useState('ru')
  const [streaming, setStreaming] = useState(false)
  const [error, setError] = useState('')
  const [health, setHealth] = useState(null)
  const [lastMeta, setLastMeta] = useState(null)
  const [copiedIndex, setCopiedIndex] = useState(null)
  const listRef = useRef(null)
  const abortRef = useRef(null)

  const loadConversations = useCallback(async () => {
    try {
      const res = await fetch('/api/conversations')
      if (res.ok) setConversations(await res.json())
    } catch { /* offline */ }
  }, [])

  useEffect(() => {
    fetch('/api/health').then((r) => r.json()).then(setHealth).catch(() => {})
    loadConversations()
  }, [loadConversations])

  useEffect(() => {
    listRef.current?.scrollTo({ top: listRef.current.scrollHeight, behavior: 'smooth' })
  }, [messages])

  function newChat() {
    abortRef.current?.abort()
    setConversationId(null)
    setMessages([])
    setError('')
    setLastMeta(null)
  }

  async function selectConversation(id) {
    abortRef.current?.abort()
    setConversationId(id)
    setError('')
    try {
      const res = await fetch(`/api/conversations/${encodeURIComponent(id)}`)
      if (!res.ok) throw new Error('Не удалось загрузить диалог')
      const data = await res.json()
      setMessages(data.messages.map((m) => ({ ...m, created_at: m.created_at })))
    } catch (err) {
      setError(err.message)
    }
  }

  async function removeConversation(id, e) {
    e.stopPropagation()
    await fetch(`/api/conversations/${encodeURIComponent(id)}`, { method: 'DELETE' })
    if (id === conversationId) newChat()
    loadConversations()
  }

  async function send(e) {
    e?.preventDefault()
    const text = input.trim()
    if (!text || streaming) return

    const controller = new AbortController()
    abortRef.current = controller
    setInput('')
    setError('')
    setStreaming(true)
    setMessages((prev) => [
      ...prev,
      { role: 'user', content: text, created_at: new Date().toISOString() },
      { role: 'assistant', content: '' },
    ])

    try {
      const res = await fetch('/api/chat/stream', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ message: text, conversation_id: conversationId, language }),
        signal: controller.signal,
      })
      if (!res.ok) throw new Error(`Ошибка сервера: ${res.status}`)

      await parseSSE(res, (event, data) => {
        if (event === 'meta') setConversationId(data.conversation_id)
        if (event === 'delta') {
          setMessages((prev) => {
            const copy = [...prev]
            const idx = copy.length - 1
            copy[idx] = { ...copy[idx], content: copy[idx].content + data.text }
            return copy
          })
        }
        if (event === 'done') {
          setConversationId(data.conversation_id)
          setLastMeta({ mode: data.mode, latency_ms: data.latency_ms, tokens_approx: data.tokens_approx })
          setMessages((prev) => {
            const copy = [...prev]
            const idx = copy.length - 1
            copy[idx] = { ...copy[idx], content: data.reply, created_at: new Date().toISOString() }
            return copy
          })
        }
        if (event === 'error') setError(data.detail || 'Ошибка генерации')
      })
      loadConversations()
    } catch (err) {
      if (err.name !== 'AbortError') setError(err.message)
    } finally {
      setStreaming(false)
      abortRef.current = null
    }
  }

  function copyMessage(content, idx) {
    navigator.clipboard?.writeText(content)
    setCopiedIndex(idx)
    setTimeout(() => setCopiedIndex(null), 1200)
  }

  const modeLabel = health?.demo_active ? 'демо-режим' : (health ? 'LLM подключена' : '…')

  return (
    <div className="layout">
      <aside className="sidebar">
        <button className="new-chat" onClick={newChat}>＋ Новый диалог</button>
        <h2>История</h2>
        <div className="conv-list">
          {conversations.length === 0 && <p className="hint">Диалогов пока нет</p>}
          {conversations.map((c) => (
            <div
              key={c.id}
              className={`conv-item ${c.id === conversationId ? 'active' : ''}`}
              onClick={() => selectConversation(c.id)}
            >
              <span className="conv-title">{c.id.slice(0, 8)}… · {c.channel}</span>
              <span className="conv-meta">{c.message_count} сообщ.</span>
              <button className="conv-del" title="Удалить" onClick={(e) => removeConversation(c.id, e)}>×</button>
            </div>
          ))}
        </div>
        <div className="sidebar-footer">
          <span className={`badge ${health?.demo_active ? 'demo' : 'llm'}`}>{modeLabel}</span>
          {health?.model && <small title={health.model}>{health.model.split('/')[1] || health.model}</small>}
        </div>
      </aside>

      <div className="app">
        <header>
          <h1>AI Chatbot</h1>
          <div className="header-right">
            {lastMeta && <small className="meta">{lastMeta.mode} · {lastMeta.latency_ms} мс · ~{lastMeta.tokens_approx} токенов</small>}
            <label>
              Язык:{' '}
              <select value={language} onChange={(e) => setLanguage(e.target.value)}>
                {LANGUAGES.map((l) => <option key={l.value} value={l.value}>{l.label}</option>)}
              </select>
            </label>
          </div>
        </header>

        <main ref={listRef} className="messages">
          {messages.length === 0 && (
            <div className="welcome">
              <h2>Чем помочь?</h2>
              <p>Потоковые ответы, несколько языков, история диалогов и интеграции с Telegram/Discord.</p>
            </div>
          )}
          {messages.map((m, i) => (
            (!m.content && !(streaming && i === messages.length - 1)) ? null : (
            <div key={i} className={`msg ${m.role}`}>
              <div className="bubble">{renderInline(m.content || (streaming && i === messages.length - 1 ? '▋' : ''))}</div>
              <div className="msg-actions">
                <span>{formatTime(m.created_at)}</span>
                {m.content && (
                  <button onClick={() => copyMessage(m.content, i)}>
                    {copiedIndex === i ? 'Скопировано' : 'Копировать'}
                  </button>
                )}
              </div>
            </div>
            )
          ))}
        </main>

        {error && <p className="error">{error}</p>}

        <form onSubmit={send}>
          <textarea
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send() }
            }}
            placeholder="Введите сообщение (Enter — отправить, Shift+Enter — новая строка)"
            rows={2}
            autoFocus
          />
          {streaming ? (
            <button type="button" className="stop" onClick={() => abortRef.current?.abort()}>Стоп</button>
          ) : (
            <button type="submit" disabled={!input.trim()}>Отправить</button>
          )}
        </form>
      </div>
    </div>
  )
}
