import { GenieReply } from "./GenieReply";
import React, { useState, useRef, useEffect } from 'react';
import { Send, Mic, MicOff, Volume2, VolumeX, Sparkles, Clock, AlertCircle, ShieldCheck, Wrench, ChevronDown } from 'lucide-react';
import type { Cart, ChatMessage, Order, UserProfile } from '../types';
import { api, API_BASE, watchOrder, getToken } from '../services/api';

interface GenieChatProps {
  profile: UserProfile;
  cartBudget: number;
  activeOrder: Order | null;
  onCartUpdated: (cart: Cart) => void;
  onNavigateDiscovery: () => void;
}

const SUGGESTED_PROMPTS = [
  'Spicy food under ₹300 in 30 minutes',
  'Show me top-rated dishes',
  'Find my usual order',
  'Preview my cart',
];

const STAGES = ['PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED'];

export const GenieChat: React.FC<GenieChatProps> = ({
  profile,
  cartBudget,
  activeOrder: initialOrder,
  onCartUpdated,
  onNavigateDiscovery,
}) => {
  const [messages, setMessages] = useState<ChatMessage[]>([
    {
      role: 'assistant',
      content: `Hi ${profile.name}! What are you craving? I’ll look for dishes in ${profile.city} that match your profile and budget.`,
    },
  ]);
  const [input, setInput] = useState('');
  const [past,setPast] = useState<{id:string;title:string}[]>([]);
  const [restoring,setRestoring] = useState(false);
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [streaming, setStreaming] = useState(false);
  const [draft,setDraft] = useState("");
  const [statusStep, setStatusStep] = useState<string | null>(null);
  const [listening, setListening] = useState(false);
  const [recordSeconds, setRecordSeconds] = useState(0);
  const [transcribing, setTranscribing] = useState(false);
  const [autoSpeak, setAutoSpeak] = useState(false);
  const [voiceError, setVoiceError] = useState<string | null>(null);
  const [liveOrder, setLiveOrder] = useState<Order | null>(initialOrder);
  const mediaRecorderRef = useRef<MediaRecorder | null>(null);
  const streamRef = useRef<MediaStream | null>(null);
  const chunksRef = useRef<Blob[]>([]);
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [opening,setOpening] = useState(false);
  const mounted = useRef(false);
  useEffect(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
      const recorder = mediaRecorderRef.current;
      if (recorder) {
        recorder.onstop = null;
        if (recorder.state === 'recording') recorder.stop();
      }
      streamRef.current?.getTracks().forEach(t=>t.stop());
      window.speechSynthesis?.cancel();
    };
  }, []);
  useEffect(()=>{
    api.conversations().then(setPast).catch(()=>setPast([]));
  },[conversationId,streaming]);
  async function restore(id:string){
    setRestoring(true);
    try {
      const data = id ? await api.history(id) : {messages:[]};
      setConversationId(id || null);
      setMessages(data.messages.length ? data.messages : [{role:'assistant',content:'What would you like? Your current cart is shared across chats.'}]);
    } catch { setStatusStep('Could not retrieve conversation'); }
    finally {setRestoring(false);}
  }
  const messagesEndRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, streaming, draft]);

  useEffect(() => {
    if (!listening) {
      setRecordSeconds(0);
      return;
    }
    const timer = setInterval(() => setRecordSeconds((s) => s + 1), 1000);
    return () => clearInterval(timer);
  }, [listening]);

  useEffect(() => {
    setLiveOrder(initialOrder);
  }, [initialOrder]);

  // G3: Live Order Tracking pushed into the chat via SSE
  useEffect(() => {
    if (!liveOrder || liveOrder.status === 'DELIVERED' || liveOrder.status === 'CANCELLED') return;
    const token = getToken();
    if (!token) return;
    return watchOrder(liveOrder.id, (updated) => {
      setLiveOrder(updated);
    });

  }, [liveOrder?.id, liveOrder?.status]);

  const speakText = (text: string) => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      const plain = text.replace(/[*_`#]/g, '').replace(/\[.*?\]/g, '');
      window.speechSynthesis.speak(new SpeechSynthesisUtterance(plain.slice(0, 350)));
    }
  };

  const stopAndTranscribe = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
      mediaRecorderRef.current.stop();
    }
  };

  const cancelRecording = () => {
    if (mediaRecorderRef.current && mediaRecorderRef.current.state === 'recording') {
      mediaRecorderRef.current.onstop = () => {
        streamRef.current?.getTracks().forEach((t) => t.stop());
        setListening(false);
      };
      mediaRecorderRef.current.stop();
    } else {
      streamRef.current?.getTracks().forEach((t) => t.stop());
      setListening(false);
    }
  };

  const startMediaRecorder = async () => {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia || typeof MediaRecorder === 'undefined') {
      setVoiceError('Microphone recording is not supported in this browser. Please type your request.');
      return;
    }
    try {
      setOpening(true);
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      if (!mounted.current) { stream.getTracks().forEach(t=>t.stop()); return; }
      streamRef.current = stream;
      const preferredTypes = ['audio/webm;codecs=opus', 'audio/webm', 'audio/mp4', 'audio/ogg'];
      const supportedType = preferredTypes.find((t) => MediaRecorder.isTypeSupported(t));
      const recorder = supportedType ? new MediaRecorder(stream, { mimeType: supportedType }) : new MediaRecorder(stream);

      chunksRef.current = [];
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunksRef.current.push(e.data);
      };
      recorder.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop());
        setListening(false);

        const blob = new Blob(chunksRef.current, { type: recorder.mimeType || 'audio/webm' });
        if (blob.size < 400) {
          setVoiceError('Recording was too short. Please speak for at least 1 second.');
          return;
        }
        setTranscribing(true);
        try {
          const formData = new FormData();
          // Send mono PCM WAV to avoid relying on provider support for browser codecs.
          const ctx = new AudioContext({sampleRate:16000});
          let decoded: AudioBuffer;
          try { decoded = await ctx.decodeAudioData(await blob.arrayBuffer()); }
          finally { await ctx.close(); }
          const samples = decoded.getChannelData(0);
          const size = samples.length*2;
          const wav = new DataView(new ArrayBuffer(44+size));
          const tag = (i:number,t:string)=>[...t].forEach((c,j)=>wav.setUint8(i+j,c.charCodeAt(0)));
          tag(0,'RIFF'); wav.setUint32(4,36+size,true); tag(8,'WAVEfmt ');
          wav.setUint32(16,16,true); wav.setUint16(20,1,true); wav.setUint16(22,1,true);
          wav.setUint32(24,decoded.sampleRate,true); wav.setUint32(28,decoded.sampleRate*2,true);
          wav.setUint16(32,2,true); wav.setUint16(34,16,true); tag(36,'data'); wav.setUint32(40,size,true);
          samples.forEach((x,i)=>wav.setInt16(44+i*2,32767*Math.max(-1,Math.min(1,x)),true));
          formData.append('file', new Blob([wav.buffer],{type:'audio/wav'}), 'voice.wav');
          if (!mounted.current) return;
          const token = getToken();
          const res = await fetch(API_BASE + '/api/voice/transcribe', {
            method: 'POST',
            headers: token ? { Authorization: `Bearer ${token}` } : {},
            body: formData,
            signal: AbortSignal.timeout(45000),
          });
          const data = await res.json();
          if (!res.ok) throw new Error(data.detail || 'Voice transcription failed');
          const text = (data.text || '').trim();
          if (!text) throw new Error('No speech detected. Please try again.');
          // Populate input so user can verify/edit before pressing Send
          setInput(prev=>[prev.trim(),text].filter(Boolean).join(" "));
          inputRef.current?.focus();
        } catch (err: unknown) {
          setVoiceError(err instanceof Error ? err.message : 'Voice transcription failed.');
        } finally {
          setTranscribing(false);
        }
      };
      mediaRecorderRef.current = recorder;
      recorder.start();
      setListening(true);
    } catch {
      setListening(false);
      streamRef.current?.getTracks().forEach(t=>t.stop());
      setVoiceError('Could not open microphone. Check the selected input and site permissions.');
    } finally {
      setOpening(false);
    }
  };

  const toggleVoice = async () => {
    setVoiceError(null);
    if (listening) {
      stopAndTranscribe();
      return;
    }

    window.speechSynthesis?.cancel();
    await startMediaRecorder();
  };

  useEffect(() => {
    if (recordSeconds >= 45 && listening) stopAndTranscribe();
  }, [recordSeconds, listening]);

  const friendlyToolLabel = (toolName: string) => {
    const labels: Record<string, string> = {
      search_restaurants: 'Finding nearby kitchens...',
      get_menu: 'Checking fresh menu & safety filters...',
      add_to_cart: 'Adding to your bag...',
      view_cart: 'Checking your bag & budget...',
      preview_order: 'Preparing your order summary...',
      place_order: 'Placing your order...',
      track_order: 'Checking live delivery status...',
      cancel_order: 'Updating your order...',
    };
    return labels[toolName] || 'Checking kitchens...';
  };

  const voiceBusy = listening || opening || transcribing;
  const sendMessage = async (textToSend?: string) => {
    const msg = (textToSend ?? input).trim();
    if (!msg || streaming || restoring || voiceBusy) return;
    setInput('');
    setMessages((prev) => [...prev, { role: 'user', content: msg }]);
    setDraft("");
    setStreaming(true);
    setStatusStep('Understanding your craving...');

    try {
      const token = getToken();
      const res = await fetch(API_BASE + '/api/chat', {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(token ? { Authorization: `Bearer ${token}` } : {}),
        },
        body: JSON.stringify({
          message: msg,
          conversation_id: conversationId,
          stream: true,
        }),
      });

      if (!res.ok) throw Error('Chat request failed. Check your session and connection.');
      if (!res.body) throw new Error('Streaming not supported');
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        const chunks = buffer.split('\n\n');
        buffer = chunks.pop() || '';

        for (const chunk of chunks) {
          const lines = chunk.split('\n');
          let evtName = 'message';
          let dataStr = '';
          for (const line of lines) {
            if (line.startsWith('event: ')) evtName = line.slice(7).trim();
            if (line.startsWith('data: ')) dataStr = line.slice(6).trim();
          }
          if (!dataStr) continue;
          const payload = JSON.parse(dataStr);

          if (evtName === 'session' && payload.conversation_id) {
            setConversationId(payload.conversation_id);
          } else if (evtName === 'tool_start') {
            setStatusStep(friendlyToolLabel(payload.tool));
          } else if (evtName === 'delta') {
            setDraft(prev => prev + payload.text);
          } else if (evtName === 'message') {
            if (payload.order) setLiveOrder(payload.order);
            setMessages((prev) => [
              ...prev,
              { role: 'assistant', content: payload.reply, tool_calls: payload.tool_traces || [] },
            ]);
            if (autoSpeak && payload.reply) speakText(payload.reply);
          } else if (evtName === 'cart') {
            onCartUpdated(payload as Cart);
          } else if (evtName === 'error') {
            setMessages((prev) => [
              ...prev,
              { role: 'assistant', content: payload.message, error: true },
            ]);
            if (payload.cart) onCartUpdated(payload.cart as Cart);
          }
        }
      }
    } catch (err: unknown) {
      setMessages((prev) => [
        ...prev,
        {
          role: 'assistant',
          content: err instanceof Error ? err.message : 'Connection issue. Your bag is safe.',
          error: true,
        },
      ]);
    } finally {
      setStreaming(false);
      setStatusStep(null);
    }
  };

  return (
    <div className="flex flex-col h-full bg-white dark:bg-stone-900 rounded-3xl border border-stone-200/80 dark:border-stone-800 shadow-sm overflow-hidden">
      {/* Consumer Header */}
      <div className="px-3 sm:px-5 py-3 border-b border-stone-100 dark:border-stone-800 flex items-center justify-between bg-gradient-to-r from-orange-50 to-amber-50/50 dark:from-stone-900 dark:to-stone-900">
        <div className="flex items-center gap-2 min-w-0">
          <div className="hidden sm:flex w-10 h-10 rounded-2xl bg-orange-600 text-white items-center justify-center shadow-sm">
            <Sparkles className="w-5 h-5" />
          </div>
          <div>
            <h2 className="font-bold text-sm text-stone-900 dark:text-stone-100">Twiggy Genie</h2>
            <p className="text-xs text-stone-500 leading-snug break-words">
              <ShieldCheck className="inline w-3.5 h-3.5 text-emerald-600 mr-1" />
              {profile.city} • {profile.diet.toUpperCase()} • ₹{cartBudget} limit
              {profile.allergens.length > 0 && ` • No ${profile.allergens.join(', ')}`}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setAutoSpeak(!autoSpeak)}
            title={autoSpeak ? 'Auto-speak replies ON' : 'Auto-speak replies OFF'}
            className={`p-2 rounded-xl border text-xs cursor-pointer transition ${
              autoSpeak
                ? 'bg-orange-600 text-white border-orange-600'
                : 'bg-white dark:bg-stone-800 border-stone-200 dark:border-stone-700 text-stone-600'
            }`}
          >
            {autoSpeak ? <Volume2 className="w-4 h-4" /> : <VolumeX className="w-4 h-4" />}
          </button>
          <button
            onClick={onNavigateDiscovery}
            className="text-xs whitespace-nowrap font-semibold px-2 py-2 rounded-xl bg-white dark:bg-stone-800 border border-stone-200 dark:border-stone-700 hover:border-orange-400 transition cursor-pointer"
          >
            Browse Menu
          </button>
        </div>
      </div>

      <div className="px-5 py-2 flex items-center gap-3 text-xs border-b border-stone-200">
        <select className="min-w-0 flex-1 bg-transparent" aria-label="Conversation history" value={conversationId||''} disabled={streaming||restoring||voiceBusy} onChange={e=>restore(e.target.value)}>
          <option value="">Choose conversation</option>
          {past.map(x=><option key={x.id} value={x.id}>{x.title}</option>)}
        </select>
        <button className="font-semibold text-orange-600" disabled={streaming||restoring||voiceBusy} onClick={()=>restore('')}>New chat</button>
      </div>
      {/* Live Order Tracker Banner inside Chat (G3) */}
      {liveOrder && !['DELIVERED','CANCELLED'].includes(liveOrder.status) && (
        <div className="mx-5 mt-4 p-3.5 rounded-2xl bg-orange-50/80 dark:bg-orange-950/30 border border-orange-200 dark:border-orange-800 space-y-2">
          <div className="flex items-center justify-between text-xs">
            <span className="font-bold text-orange-900 dark:text-orange-200 flex items-center gap-1.5">
              <Clock className="w-4 h-4 text-orange-600 animate-pulse" />
              Live Order ({liveOrder.restaurant_name})
            </span>
            <span className="font-semibold text-orange-700 dark:text-orange-300">
              {liveOrder.status.replace(/_/g, ' ')} • ~{liveOrder.eta_minutes}m
            </span>
          </div>
          {liveOrder.status !== 'CANCELLED' && (
            <div className="grid grid-cols-5 gap-1.5">
              {STAGES.map((st, idx) => {
                const done = idx <= STAGES.indexOf(liveOrder.status);
                return (
                  <div key={st} className={`h-1.5 rounded-full ${done ? 'bg-orange-600' : 'bg-orange-200 dark:bg-stone-700'}`} />
                );
              })}
            </div>
          )}
        </div>
      )}

      {/* Messages */}
      <div className="flex-1 min-h-0 overflow-y-auto p-3 sm:p-5 space-y-4">
        {messages.map((m, idx) => (
          <div key={idx} className={`flex flex-col ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
            <div
              className={`max-w-[82%] rounded-2xl px-4 py-3 text-sm leading-relaxed whitespace-pre-wrap ${
                m.role === 'user'
                  ? 'bg-orange-600 text-white rounded-br-sm shadow-sm'
                  : m.error
                  ? 'bg-amber-50 dark:bg-amber-950/40 border border-amber-200 text-amber-900 dark:text-amber-200'
                  : 'bg-stone-100 dark:bg-stone-800 text-stone-900 dark:text-stone-100 rounded-bl-sm'
              }`}
            >
              {m.error && <AlertCircle className="w-4 h-4 inline mr-1.5 text-amber-600" />}
              {m.role === "assistant" ? <GenieReply text={m.content} /> : m.content}
              {m.role === 'assistant' && !m.error && (
                <button
                  onClick={() => speakText(m.content)}
                  title="Read aloud"
                  className="ml-2 inline-flex text-stone-400 hover:text-orange-600 cursor-pointer"
                >
                  <Volume2 className="w-3.5 h-3.5" />
                </button>
              )}
            </div>
            {m.tool_calls && m.tool_calls.length > 0 && (
              <details className="mt-1 max-w-[82%] text-[11px] text-stone-500">
                <summary className="inline-flex items-center gap-1 cursor-pointer hover:text-orange-600 select-none">
                  <Wrench className="w-3 h-3" /> {m.tool_calls.length} Genie step(s) <ChevronDown className="w-3 h-3" />
                </summary>
                <div className="mt-1 flex flex-wrap gap-1.5">
                  {m.tool_calls.map((tc, i) => (
                    <span
                      key={i}
                      className="px-2 py-0.5 rounded-full bg-white dark:bg-stone-900 border border-stone-200 dark:border-stone-700"
                    >
                      {tc.tool} {tc.ok ? '✓' : '✗'} {tc.duration_ms ? `(${tc.duration_ms}ms)` : ''}
                    </span>
                  ))}
                </div>
              </details>
            )}
          </div>
        ))}

        {streaming && (
          <div className="flex items-start">
            <div className="px-4 py-2.5 rounded-2xl bg-orange-50 dark:bg-stone-800 text-xs font-medium text-orange-700 dark:text-orange-300 animate-pulse">
              {draft ? <GenieReply text={draft} streaming /> : statusStep || 'Genie is preparing your suggestions...'}
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      {/* Quick Prompts */}
      <div className="shrink-0 px-4 py-2.5 border-t border-stone-100 dark:border-stone-800 flex gap-2 overflow-x-auto">
        {SUGGESTED_PROMPTS.map((p, i) => (
          <button
            key={i}
            onClick={() => sendMessage(p)}
            disabled={streaming||restoring||voiceBusy}
            className="shrink-0 text-xs px-3.5 py-1.5 rounded-full bg-stone-100 dark:bg-stone-800 hover:bg-orange-100 dark:hover:bg-orange-950/40 text-stone-700 dark:text-stone-300 transition cursor-pointer"
          >
            {p}
          </button>
        ))}
      </div>

      {/* Listening / Transcribing Banner */}
      {(listening || transcribing) && (
        <div className="px-4 py-2.5 bg-orange-50 border-t border-orange-200 text-xs font-semibold text-orange-800 flex items-center justify-between">
          <span className="flex items-center gap-2">
            <span className="w-2.5 h-2.5 rounded-full bg-red-500 animate-ping" />
            {transcribing
              ? 'Converting your voice to text...'
              : `Recording (${String(Math.floor(recordSeconds / 60)).padStart(2, '0')}:${String(recordSeconds % 60).padStart(2, '0')}) · Stop to transcribe online`}
          </span>
          {listening && (
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={cancelRecording}
                className="px-2.5 py-1 rounded-lg border border-stone-300 bg-white text-stone-600 cursor-pointer"
              >
                Cancel
              </button>
              <button
                type="button"
                onClick={stopAndTranscribe}
                className="px-3 py-1 rounded-lg bg-orange-600 text-white cursor-pointer"
              >
                Stop &amp; Review
              </button>
            </div>
          )}
        </div>
      )}

      {/* Voice Error Banner */}
      {voiceError && (
        <div className="px-4 py-2 bg-amber-50 border-t border-amber-200 text-xs text-amber-800 flex items-center justify-between">
          <span>{voiceError}</span>
          <button onClick={() => setVoiceError(null)} className="font-bold ml-2 cursor-pointer">×</button>
        </div>
      )}

      {opening && <span role="status" className="px-4 text-xs">Waiting for microphone access…</span>}
      {/* Composer */}
      <form
        onSubmit={(e) => {
          e.preventDefault();
          if (!opening && !listening && !transcribing) sendMessage();
        }}
        className="p-2 sm:p-3.5 border-t border-stone-100 dark:border-stone-800 flex items-center gap-2"
      >
        <button
          type="button"
          disabled={opening||transcribing||streaming||restoring} onClick={toggleVoice}
          className={`p-3 rounded-2xl border transition cursor-pointer ${
            listening
              ? 'bg-red-50 border-red-300 text-red-600'
              : 'border-stone-200 dark:border-stone-700 text-stone-600 dark:text-stone-300 hover:bg-stone-100 dark:hover:bg-stone-800'
          }`}
          title="Speak your order" aria-label={listening ? 'Stop recording' : 'Speak your order'}
        >
          {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
        </button>
        <input
          readOnly={voiceBusy}
          ref={inputRef}
          value={input}
          onChange={(e) => setInput(e.target.value)}
          placeholder="Tell Genie what you'd like to eat..."
          className="min-w-0 flex-1 px-3 py-3 rounded-2xl bg-stone-100/80 dark:bg-stone-800 text-sm focus:outline-none focus:ring-2 focus:ring-orange-500"
        />
        <button
          type="submit"
          disabled={opening||listening||transcribing||streaming || !input.trim()}
          className="px-5 py-3 rounded-2xl bg-orange-600 hover:bg-orange-700 disabled:opacity-40 text-white font-semibold text-sm flex items-center gap-1.5 shadow-sm cursor-pointer"
        >
          <Send className="w-4 h-4" /> Send
        </button>
      </form>
    </div>
  );
};
