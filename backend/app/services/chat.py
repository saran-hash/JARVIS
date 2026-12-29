from langchain_core.messages import AIMessage, HumanMessage, SystemMessage
from langchain_google_genai import ChatGoogleGenerativeAI

from ..config import GEMINI_API_KEY, GEMINI_MODEL

SYSTEM_PROMPT = """You are JARVIS, a helpful personal AI assistant.
Be clear, accurate, and practical. Use the conversation history to maintain context.
If you are unsure about something, say so instead of inventing details."""


class ChatConfigurationError(Exception):
    pass


class ChatProviderError(Exception):
    pass


class ChatService:
    def generate_reply(self, history: list[tuple[str, str]]) -> str:
        if not GEMINI_API_KEY:
            raise ChatConfigurationError(
                "GEMINI_API_KEY is missing. Add it to backend/.env and restart the server."
            )

        messages = [SystemMessage(content=SYSTEM_PROMPT)]
        for role, content in history:
            if role == "user":
                messages.append(HumanMessage(content=content))
            elif role == "assistant":
                messages.append(AIMessage(content=content))

        try:
            model = ChatGoogleGenerativeAI(
                model=GEMINI_MODEL,
                google_api_key=GEMINI_API_KEY,
                temperature=0.3,
            )
            response = model.invoke(messages)
            if isinstance(response.content, str):
                reply = response.content.strip()
            else:
                reply = "\n".join(
                    str(part.get("text", "")) for part in response.content
                    if isinstance(part, dict) and part.get("text")
                ).strip()
            if not reply:
                raise ChatProviderError("Gemini returned an empty response.")
            return reply
        except ChatProviderError:
            raise
        except Exception as exc:
            # Do not expose provider internals or credentials to API clients.
            raise ChatProviderError("The Gemini request failed. Check the server logs and model configuration.") from exc
