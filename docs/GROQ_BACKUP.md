# Groq backup for Genie chat

Run python setup_groq.py from the project directory with a Groq key.
The setup replaces the provider settings in .env and removes the obsolete
OpenAI backup module, test and guide. Never commit .env.
Run python check_groq.py for a one-request live tool-selection test.

Gemini remains primary. GROQ_FALLBACK=true enables requests to Groq when
Gemini fails before visible output or a write, or when no Gemini key is set.
Chat history, preferences and retrieved menu data may go to Groq.
The Groq endpoint uses the OpenAI-compatible protocol. No OpenAI account
or key is required. GROQ_MODEL defaults to qwen/qwen3.8-27b.
Set GROQ_FALLBACK=false to opt out. Restart after changing settings.
The backup sends final text in one block. Tool events remain visible.
Voice transcription and Evaluate.cmd still use Gemini. Free quotas apply.
