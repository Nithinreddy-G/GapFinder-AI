import os
import time

from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()

API_KEY = os.getenv("GEMINI_API_KEY")

if not API_KEY:
    raise ValueError("Gemini API key not configured. Check your .env file.")

PRIMARY_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
MODEL_FALLBACKS = [
    PRIMARY_MODEL,
    "gemini-3.1-flash-lite",
    "gemini-3.5-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
]

# Limit each Gemini request to 30 seconds.
client = genai.Client(
    api_key=API_KEY,
    http_options=types.HttpOptions(timeout=30000)
)


class GeminiTemporaryUnavailable(RuntimeError):
    pass


class GeminiRequestError(RuntimeError):
    pass


def generate_text(prompt, temperature=0.2, max_tokens=1500):
    last_error = None

    for model_index, model_name in enumerate(dict.fromkeys(MODEL_FALLBACKS)):
        try:
            response = client.models.generate_content(
                model=model_name,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=temperature,
                    max_output_tokens=max_tokens
                )
            )

            if not response.text:
                raise RuntimeError("Gemini returned an empty response.")

            return response.text

        except Exception as error:
            last_error = error
            error_message = str(error).lower()
            temporary_error = any(code in error_message for code in [
                "503", "429", "500", "504", "unavailable",
                "resource_exhausted", "deadline exceeded",
                "deadline_exceeded", "timeout", "not_found"
            ])
            permanent_error = any(code in error_message for code in [
                "api_key", "invalid api", "permission denied",
                "unauthenticated", "invalid_argument"
            ])

            if permanent_error:
                raise GeminiRequestError(
                    "Gemini rejected the request. Check API key and model configuration."
                ) from error

            if temporary_error and model_index < len(dict.fromkeys(MODEL_FALLBACKS)) - 1:
                time.sleep(2 * (model_index + 1))
                continue

    raise GeminiTemporaryUnavailable(
        "Gemini is temporarily unavailable after trying available models. "
        "Please try again later."
    ) from last_error


def generate_answer(question, retrieved_chunks):

    if not retrieved_chunks:
        return "I couldn't find relevant information in your uploaded study material."

    context = ""

    for index, chunk in enumerate(retrieved_chunks, start=1):

        context += f"""
Source {index}:
Filename: {chunk['source']}
Page: {chunk['page_number']}

Content:
{chunk['content']}
"""

    prompt = f"""
You are GapFinder AI, an educational study assistant.

Answer the student's question using ONLY the provided study material.

Rules:
1. Do not use outside knowledge.
2. Do not invent information.
3. If the material does not contain the answer, clearly say so.
4. Explain concepts in simple language.

STUDY MATERIAL:
{context}

STUDENT QUESTION:
{question}

Provide a clear and educational answer.
"""

    return generate_text(
        prompt,
        temperature=0.2,
        max_tokens=700
    )