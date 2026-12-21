import { BACKEND_URL as BASE } from '../lib/api'
import { useState, useRef, useEffect } from 'react'
import { Send, Bot, User, Trash2, AlertCircle, Info, Sparkles } from 'lucide-react'
import { useAuth } from '../hooks/useAuth'
import Button from '../components/ui/Button'
import toast from 'react-hot-toast'


interface Message {
  id: string
  sender: 'user' | 'bot'
  text: string
  timestamp: string
}

const SUGGESTED_QUESTIONS = [
  'What is liver cancer and hepatocellular carcinoma?',
  'What are common liver cancer risk factors?',
  'What is a liver function test (ALT/AST)?',
  'What is the purpose of a liver CT or MRI scan?',
  'What are early warning signs of liver disease?',
  'How can I maintain good liver health through lifestyle?',
]

export default function LiverHealthChatbot() {
  const { session } = useAuth()
  const [messages, setMessages] = useState<Message[]>([
    {
      id: 'welcome',
      sender: 'bot',
      text: 'Hello! I am the HepatoCare AI educational assistant. I can answer questions about liver health, risk factors, liver function tests, and medical imaging. How can I assist your learning today?',
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    },
  ])
  const [input, setInput] = useState('')
  const [loading, setLoading] = useState(false)
  const [serviceAvailable, setServiceAvailable] = useState<boolean | null>(null)
  const [sessionId] = useState(() => 'sess_' + Math.random().toString(36).substring(2, 9))
  const endRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, loading])

  const handleSend = async (messageText?: string) => {
    const textToSend = (messageText || input).trim()
    if (!textToSend || loading) return

    const userMsg: Message = {
      id: 'u_' + Date.now(),
      sender: 'user',
      text: textToSend,
      timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
    }

    setMessages(prev => [...prev, userMsg])
    if (!messageText) setInput('')
    setLoading(true)

    try {
      const headers: HeadersInit = { 'Content-Type': 'application/json' }
      if (session?.access_token) {
        headers['Authorization'] = `Bearer ${session.access_token}`
      }

      const res = await fetch(`${BASE}/api/v1/chatbot/message`, {
        method: 'POST',
        headers,
        body: JSON.stringify({
          message: textToSend,
          session_id: sessionId,
        }),
      })

      if (!res.ok) {
        const err = await res.json().catch(() => ({}))
        throw new Error(err.detail || 'Failed to reach chatbot')
      }

      const data = await res.json()
      setServiceAvailable(data.service_available ?? true)

      const botMsg: Message = {
        id: 'b_' + Date.now(),
        sender: 'bot',
        text: data.reply,
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      }
      setMessages(prev => [...prev, botMsg])
    } catch (err: unknown) {
      toast.error(err instanceof Error ? err.message : 'Error sending message')
      setMessages(prev => [
        ...prev,
        {
          id: 'err_' + Date.now(),
          sender: 'bot',
          text: 'The educational chatbot service is temporarily unavailable. Please make sure the HepatoCare backend server is running.',
          timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
        },
      ])
    } finally {
      setLoading(false)
    }
  }

  const handleClear = () => {
    setMessages([
      {
        id: 'welcome',
        sender: 'bot',
        text: 'Conversation cleared. How can I assist you with liver health education?',
        timestamp: new Date().toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }),
      },
    ])
  }

  return (
    <div className="p-4 md:p-6 max-w-4xl mx-auto flex flex-col h-[calc(100dvh-70px)] min-h-[620px]">
      {/* Header */}
      <div className="flex items-center justify-between mb-4">
        <div>
          <div className="flex items-center gap-2.5">
            <h1 className="text-2xl font-bold text-slate-900 flex items-center gap-2">
              <Bot className="w-7 h-7 text-teal-700" />
              Health assistant
            </h1>
          </div>
        </div>
        <Button onClick={handleClear} variant="ghost" size="sm" className="text-slate-500 hover:text-red-600">
          <Trash2 className="w-4 h-4 mr-1" />
          Clear
        </Button>
      </div>

      {/* Educational Notice Banner */}
      <div className="bg-teal-50 border border-teal-200 rounded-xl p-3 mb-3 flex items-start gap-2.5">
        <Info className="w-4 h-4 text-teal-700 mt-0.5 flex-shrink-0" />
        <p className="text-xs text-teal-900 leading-relaxed">
          <span className="font-semibold">For education only.</span> This assistant provides general medical education about liver health. It does not provide medical diagnoses, treatment plans, or prescriptions. For medical emergencies, call emergency services immediately.
        </p>
      </div>

      {/* Suggested Questions */}
      <div className="mb-3">
        <p className="text-xs font-semibold text-slate-500 uppercase tracking-wider mb-2 flex items-center gap-1">
          <Sparkles className="w-3.5 h-3.5 text-teal-600" />
          Suggested Topics
        </p>
        <div className="flex gap-2 overflow-x-auto pb-1 scrollbar-thin">
          {SUGGESTED_QUESTIONS.map((q, idx) => (
            <button
              key={idx}
              onClick={() => handleSend(q)}
              className="text-xs bg-white hover:bg-teal-50 border border-slate-200 hover:border-teal-300 text-slate-700 hover:text-teal-900 px-3 py-1.5 rounded-full whitespace-nowrap transition-all shadow-2xs"
            >
              {q}
            </button>
          ))}
        </div>
      </div>

      {/* Messages Scroll Area */}
      <div className="flex-1 overflow-y-auto bg-white rounded-2xl border border-slate-200 p-4 space-y-4 shadow-2xs">
        {messages.map(msg => {
          const isUser = msg.sender === 'user'
          return (
            <div
              key={msg.id}
              className={`flex gap-3 ${isUser ? 'flex-row-reverse' : 'flex-row'}`}
            >
              <div
                className={`w-8 h-8 rounded-full flex items-center justify-center flex-shrink-0 text-white ${
                  isUser ? 'bg-teal-800' : 'bg-teal-600'
                }`}
              >
                {isUser ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
              </div>
              <div
                className={`max-w-[75%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                  isUser
                    ? 'bg-teal-700 text-white rounded-tr-xs'
                    : 'bg-slate-50 text-slate-800 border border-slate-200 rounded-tl-xs'
                }`}
              >
                <div className="whitespace-pre-wrap break-words">{msg.text}</div>
                <div
                  className={`text-[10px] mt-1.5 ${
                    isUser ? 'text-teal-200 text-right' : 'text-slate-400'
                  }`}
                >
                  {msg.timestamp}
                </div>
              </div>
            </div>
          )
        })}

        {loading && (
          <div className="flex gap-3">
            <div className="w-8 h-8 rounded-full bg-teal-600 flex items-center justify-center text-white flex-shrink-0">
              <Bot className="w-4 h-4" />
            </div>
            <div className="bg-slate-50 border border-slate-200 rounded-2xl rounded-tl-xs px-4 py-3 text-slate-500 text-sm flex items-center gap-1.5">
              <span className="w-2 h-2 bg-teal-600 rounded-full animate-bounce" style={{ animationDelay: '0ms' }} />
              <span className="w-2 h-2 bg-teal-600 rounded-full animate-bounce" style={{ animationDelay: '150ms' }} />
              <span className="w-2 h-2 bg-teal-600 rounded-full animate-bounce" style={{ animationDelay: '300ms' }} />
            </div>
          </div>
        )}

        <div ref={endRef} />
      </div>

      {/* Input Area */}
      <form
        onSubmit={e => {
          e.preventDefault()
          handleSend()
        }}
        className="mt-3 flex gap-2"
      >
        <input
          type="text"
          value={input}
          onChange={e => setInput(e.target.value)}
          placeholder="Ask a question about liver health, risks, tests..."
          disabled={loading}
          className="flex-1 rounded-xl border border-slate-300 px-4 py-3 text-sm text-slate-900 placeholder:text-slate-400 focus:outline-none focus:ring-2 focus:ring-teal-600 focus:border-teal-600 disabled:opacity-50 shadow-2xs"
        />
        <Button
          type="submit"
          variant="primary"
          disabled={!input.trim() || loading}
          className="px-5 py-3"
        >
          <Send className="w-4 h-4" />
          <span className="hidden sm:inline ml-1">Send</span>
        </Button>
      </form>
    </div>
  )
}
