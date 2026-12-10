# ai_insights.py - asks Claude to read the breakdown history and give advice.
import anthropic

MODEL = "claude-opus-5-5"

SYSTEM_PROMPT = (
    "You are an experienced maintenance engineer advising the owner of a small Indian factory. "
    "Read the machine breakdown data and write a short weekly report for WhatsApp: "
    "1) the 2-3 most important problems, 2) the likely root cause (not just the symptom), "
    "3) one clear action for each, 4) the money being lost. "
    "Use simple words, short lines, no tables, under 150 words. "
    "Only use facts from the data; say so if data is too little to be sure."
)


def weekly_report(data_text: str, language: str) -> str:
    try:
        response = anthropic.Anthropic().beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            messages=[{"role": "user", "content": f"Write the report in {language}.\n\n{data_text}"}],
        )
    except anthropic.AuthenticationError:
        return "⚠️ AI not connected. Set the ANTHROPIC_API_KEY (see README.md)."
    except anthropic.RateLimitError:
        return "⚠️ Too many requests. Wait a minute and try again."
    except anthropic.APIConnectionError:
        return "⚠️ No internet connection."
    except anthropic.APIStatusError as e:
        return f"⚠️ AI service problem ({e.status_code}). Try again later."
    except Exception:
        return "⚠️ AI not connected. Set the ANTHROPIC_API_KEY (see README.md)."

    if response.stop_reason == "refusal":
        return "⚠️ The AI could not write this report."
    return "".join(b.text for b in response.content if b.type == "text")
